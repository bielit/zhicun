package cn.shiying.workshop.engine

import android.content.Context
import android.util.AtomicFile
import cn.shiying.workshop.Diagnostic
import cn.shiying.workshop.WorkshopException
import com.yausername.ffmpeg.FFmpeg
import com.yausername.youtubedl_android.YoutubeDL
import kotlinx.coroutines.Dispatchers
import kotlinx.coroutines.sync.Mutex
import kotlinx.coroutines.sync.withLock
import kotlinx.coroutines.withContext
import org.json.JSONObject
import java.io.File
import java.util.UUID
import java.util.concurrent.TimeUnit

class RuntimeInstaller(private val context: Context, private val proxies: ProxyResolver) {
    private val mutex = Mutex()
    private val root = File(context.noBackupFilesDir, "shiying_runtime")
    private val native = File(context.applicationInfo.nativeLibraryDir)
    private val packages = File(context.noBackupFilesDir, "youtubedl-android/packages")
    private val pythonHome = File(packages, "python/usr")
    private val updateDir = File(root, "updates")
    private val activeUpdate = AtomicFile(File(updateDir, "active"))
    private var installed: File? = null

    data class Runtime(val root: File, val wheel: File, val python: File, val ffmpeg: File,
        val ffprobe: File, val env: Map<String, String>) {
        fun python(vararg argv: String): ProcessBuilder =
            ProcessBuilder(listOf(python.absolutePath, "-B", "-s") + argv).directory(root).apply {
                environment().putAll(env)
            }
    }

    @Suppress("DEPRECATION")
    private fun install(): File {
        installed?.let { return it }
        try {
            YoutubeDL.getInstance().init(context)
            FFmpeg.getInstance().init(context)
            val build = context.packageManager.getPackageInfo(context.packageName, 0).lastUpdateTime
            val version = File(root, "apk-$build")
            val ready = File(version, ".ready")
            if (!ready.isFile) {
                copyAssets("shiying_shared", File(version, "shared"))
                ready.writeText("v1")
            }
            installed = version
            return version
        } catch (e: LinkageError) {
            // Class initialization and native loading failures bypass catch (Exception).
            throw installFailure(e)
        } catch (e: Exception) {
            throw installFailure(e)
        }
    }

    private fun installFailure(error: Throwable) =
        WorkshopException("手机的解析工具没能准备好，请检查剩余空间或重新安装应用。", "ENGINE",
            Diagnostic.fromFailure("ipc", error, "安装应用内 Python 与媒体工具"), error)

    private fun copyAssets(path: String, file: File) {
        val entries = context.assets.list(path).orEmpty()
        if (entries.isNotEmpty()) {
            file.mkdirs()
            entries.forEach { copyAssets("$path/$it", File(file, it)) }
        } else {
            file.parentFile?.mkdirs()
            context.assets.open(path).use { input -> file.outputStream().use { input.copyTo(it) } }
        }
    }

    private fun builtin(version: File) = File(version, "shared/wheels/yt_dlp.whl")
    private fun selected(version: File): File {
        val name = runCatching { activeUpdate.readFully().toString(Charsets.UTF_8) }.getOrNull()
        return name?.takeIf { it.matches(Regex("[a-f0-9-]{36}\\.whl")) }
            ?.let { File(updateDir, it) }?.takeIf { it.isFile } ?: builtin(version)
    }

    private fun config(version: File, wheel: File): Runtime {
        val ffmpeg = File(native, "libffmpeg.so")
        val ffprobe = File(native, "libffprobe.so")
        val python = File(native, "libpython.so")
        val cert = File(pythonHome, "etc/tls/cert.pem")
        if (!python.canExecute() || !cert.isFile) {
            val missing = if (!python.canExecute()) python.name else cert.name
            throw WorkshopException("安装包里的解析工具不完整，请重新安装。", "ENGINE",
                Diagnostic("ipc", "RuntimeUnavailable", "无法加载 $missing。",
                    trace = listOf("检查内置 Python 与证书")))
        }
        return Runtime(version, wheel, python, ffmpeg, ffprobe, mapOf(
            "LD_LIBRARY_PATH" to listOf(File(pythonHome, "lib"), File(packages, "ffmpeg/usr/lib"), native).joinToString(":") { it.path },
            "PYTHONHOME" to pythonHome.path,
            "SSL_CERT_FILE" to cert.path,
            "PYTHONPATH" to listOf(version.path, wheel.path).joinToString(":"),
            "PYTHONUTF8" to "1",
            "PYTHONNOUSERSITE" to "1",
            "TMPDIR" to context.cacheDir.path,
            "HOME" to version.path
        ))
    }

    suspend fun runtime(): Runtime = withContext(Dispatchers.IO) {
        mutex.withLock { val version = install(); config(version, selected(version)) }
    }

    suspend fun version(): String = withContext(Dispatchers.IO) {
        mutex.withLock { val version = install(); versionOf(config(version, selected(version))) }
    }

    suspend fun restore(): String = withContext(Dispatchers.IO) {
        mutex.withLock {
            val version = install()
            val result = versionOf(config(version, builtin(version)))
            activeUpdate.delete()
            result
        }
    }

    suspend fun update(settings: ProxySettings): String = withContext(Dispatchers.IO) {
        mutex.withLock {
            val version = install()
            val runtime = config(version, selected(version))
            val current = runCatching { versionOf(runtime) }.getOrNull()
            updateDir.mkdirs()
            val candidate = File(updateDir, UUID.randomUUID().toString() + ".whl")
            val routes = JSONObject()
            // Only these fixed HTTPS origins receive the update requests.
            if (settings.address.isBlank()) listOf("pypi.org", "files.pythonhosted.org").forEach { host ->
                routes.put(host, proxies.route("https://$host/") ?: JSONObject.NULL)
            }
            val input = JSONObject().put("proxy", settings.workerPayload()).put("routes", routes).put("current", current)
            try {
                val expected = runPython(runtime, UPDATE, listOf(candidate.path), input.toString(), 120)
                if (expected == current && !candidate.isFile) return@withLock expected
                val actual = versionOf(config(version, candidate))
                if (actual != expected) throw WorkshopException("新版解析器试运行失败，仍使用原来的版本。")
                val sink = activeUpdate.startWrite()
                try {
                    sink.write(candidate.name.toByteArray(Charsets.UTF_8))
                    activeUpdate.finishWrite(sink)
                } catch (e: Exception) {
                    activeUpdate.failWrite(sink)
                    throw e
                }
                actual
            } catch (e: Exception) {
                candidate.delete()
                throw e
            }
        }
    }

    private fun versionOf(runtime: Runtime): String {
        if (!runtime.wheel.isFile) throw WorkshopException("安装包缺少内置解析器。")
        return runPython(runtime, VERSION, emptyList(), "", 30)
    }

    private fun runPython(runtime: Runtime, script: String, args: List<String>, input: String, seconds: Long): String {
        val process = runtime.python("-c", script, *args.toTypedArray()).start()
        val output = java.io.ByteArrayOutputStream()
        val out = kotlin.concurrent.thread(isDaemon = true) {
            runCatching { process.inputStream.use { output.write(it.readNBytes(4096)) } }
        }
        val err = kotlin.concurrent.thread(isDaemon = true) {
            runCatching { process.errorStream.use { stream -> val buf = ByteArray(4096); while (stream.read(buf) >= 0) Unit } }
        }
        try {
            process.outputStream.bufferedWriter(Charsets.UTF_8).use { it.write(input) }
            if (!process.waitFor(seconds, TimeUnit.SECONDS)) throw WorkshopException("解析器响应太慢，请稍后重试。")
            out.join(1000)
            if (process.exitValue() != 0) throw WorkshopException("解析器检查失败，请检查网络或恢复内置版。")
            return output.toString("UTF-8").trim().takeIf { it.matches(Regex("[0-9][0-9.]{3,40}")) }
                ?: throw WorkshopException("解析器没有返回可用版本。")
        } finally {
            if (process.isAlive) process.destroyForcibly()
            runCatching { process.inputStream.close() }
            runCatching { process.errorStream.close() }
            err.join(300)
        }
    }

    private companion object {
        val VERSION = """
            from yt_dlp.version import __version__
            from shared.engine.extract import catalog, youtube_dl
            from shared.engine.transport import Transport
            sample = {'id': 'sample', 'title': 'sample', 'url': 'https://example.com/test.mp4', 'ext': 'mp4'}
            assert catalog(sample)[0][0]['id'] == 'sample'
            with youtube_dl(Transport(mode='direct')):
                pass
            print(__version__)
        """.trimIndent()

        val UPDATE = """
            import hashlib, json, re, sys
            from urllib.parse import urlsplit
            from shared.engine.transport import Transport


            settings = json.load(sys.stdin)
            allowed = {'pypi.org', 'files.pythonhosted.org'}
            def route(url):
                u = urlsplit(url)
                if u.scheme != 'https' or u.hostname not in allowed or u.port not in (None, 443):
                    raise ValueError('origin')
                return settings['routes'].get(u.hostname)
            class UpdateTransport(Transport):
                def route(self, url):
                    route(url)
                    return super().route(url)
            net = UpdateTransport(**settings['proxy'], resolver=route)
            def get(url, limit):
                route(url)
                with net.open(url) as result:
                    data = result.read(limit + 1)
                    if len(data) > limit:
                        raise ValueError('size')
                    return data
            doc = json.loads(get('https://pypi.org/pypi/yt-dlp/json', 8 * 1024 * 1024))
            version = doc['info']['version']
            assert re.fullmatch(r'\d{4}\.\d{1,2}\.\d{1,2}', version)
            current = settings.get('current')
            if not current or tuple(map(int, version.split("."))) > tuple(map(int, current.split("."))):
                entry = next(r for r in doc['urls'] if not r.get('yanked') and
                             r['filename'] == f'yt_dlp-{version}-py3-none-any.whl')
                data = get(entry['url'], 16 * 1024 * 1024)
                assert len(data) == entry['size'] and hashlib.sha256(data).hexdigest() == entry['digests']['sha256']
                with open(sys.argv[1], 'xb') as file:
                    file.write(data)
            else:
                version = current
            print(version)
        """.trimIndent()
    }
}
