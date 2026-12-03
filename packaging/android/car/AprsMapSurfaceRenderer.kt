package __APP_PACKAGE__.car

import android.graphics.Bitmap
import android.graphics.BitmapFactory
import android.graphics.Canvas
import android.graphics.Color
import android.graphics.ColorMatrix
import android.graphics.ColorMatrixColorFilter
import android.graphics.Paint
import android.graphics.Path
import android.graphics.Rect
import android.graphics.RectF
import android.os.Handler
import android.os.Looper
import android.util.LruCache
import androidx.car.app.AppManager
import androidx.car.app.CarContext
import androidx.car.app.SurfaceCallback
import androidx.car.app.SurfaceContainer
import java.io.File
import java.net.HttpURLConnection
import java.net.URL
import java.text.SimpleDateFormat
import java.util.Date
import java.util.Locale
import java.util.concurrent.ConcurrentHashMap
import kotlin.math.PI
import kotlin.math.abs
import kotlin.math.asinh
import kotlin.math.cos
import kotlin.math.floor
import kotlin.math.ln
import kotlin.math.max
import kotlin.math.min
import kotlin.math.pow
import kotlin.math.roundToInt
import kotlin.math.sinh
import kotlin.math.tan

class AprsMapSurfaceRenderer(private val carContext: CarContext) : SurfaceCallback {

    private var surfaceContainer: SurfaceContainer? = null
    private var visibleArea: Rect? = null
    private var stableArea: Rect? = null

    private var state: CarState? = null
    private var stations: List<CarStation> = emptyList()

    private var centerLat: Double = 35.96
    private var centerLon: Double = -83.92
    private var zoom: Double = 10.5
    private var followMe: Boolean = true
    private var lastRadiusMi: Int = -1

    private val mainHandler = Handler(Looper.getMainLooper())
    private val tileCache = object : LruCache<String, Bitmap>(160) {}
    private val inFlight = ConcurrentHashMap.newKeySet<String>()
    private val failedUntil = ConcurrentHashMap<String, Long>()
    private val tileDir = File(carContext.cacheDir, "car_tiles").apply { mkdirs() }

    @Volatile
    private var redrawScheduled = false
    private val redrawRunnable = Runnable {
        redrawScheduled = false
        drawFrame()
    }

    companion object {
        private const val TILE_RETRY_COOLDOWN_MS = 60_000L
    }

    private val bgPaint = Paint().apply { color = Color.rgb(18, 22, 28) }
    private val gridPaint = Paint(Paint.ANTI_ALIAS_FLAG).apply {
        color = Color.argb(45, 110, 145, 180)
        strokeWidth = 1.5f
    }
    private val ringPaint = Paint(Paint.ANTI_ALIAS_FLAG).apply {
        color = Color.argb(110, 90, 190, 255)
        style = Paint.Style.STROKE
        strokeWidth = 2f
    }
    private val ringTextPaint = Paint(Paint.ANTI_ALIAS_FLAG).apply {
        color = Color.argb(180, 150, 215, 255)
        textSize = 22f
    }
    private val baseTilePaint = Paint().apply {
        // Subtle dark-mode inversion/dimming so OSM stays high-contrast and glare-free in the car
        val cm = ColorMatrix(
            floatArrayOf(
                -0.82f, 0f, 0f, 0f, 225f,
                0f, -0.82f, 0f, 0f, 228f,
                0f, 0f, -0.78f, 0f, 232f,
                0f, 0f, 0f, 1f, 0f,
            )
        )
        colorFilter = ColorMatrixColorFilter(cm)
    }
    private val radarTilePaint = Paint().apply {
        alpha = 165
    }
    private val stationPaint = Paint(Paint.ANTI_ALIAS_FLAG)
    private val stationStrokePaint = Paint(Paint.ANTI_ALIAS_FLAG).apply {
        color = Color.WHITE
        style = Paint.Style.STROKE
        strokeWidth = 2.5f
    }
    private val pillBgPaint = Paint(Paint.ANTI_ALIAS_FLAG).apply {
        color = Color.argb(200, 14, 18, 24)
    }
    private val pillTextPaint = Paint(Paint.ANTI_ALIAS_FLAG).apply {
        color = Color.WHITE
        textSize = 24f
        isFakeBoldText = true
    }
    private val hudBgPaint = Paint(Paint.ANTI_ALIAS_FLAG).apply {
        color = Color.argb(205, 16, 22, 30)
    }
    private val hudTextPaint = Paint(Paint.ANTI_ALIAS_FLAG).apply {
        color = Color.WHITE
        textSize = 24f
    }
    private val meFillPaint = Paint(Paint.ANTI_ALIAS_FLAG).apply {
        color = Color.rgb(56, 189, 248)
    }

    fun register() {
        carContext.getCarService(AppManager::class.java).setSurfaceCallback(this)
    }

    fun updateData(newState: CarState?, newStations: List<CarStation>) {
        state = newState
        stations = newStations
        val s = newState
        if (s != null) {
            val radiusChanged = s.settings.viewRadiusMi != lastRadiusMi
            if (radiusChanged) {
                lastRadiusMi = s.settings.viewRadiusMi
                if (followMe) {
                    recomputeDefaultZoom(s.settings.viewRadiusMi)
                }
            }
            if (followMe && s.position != null) {
                centerLat = s.position.lat
                centerLon = s.position.lon
            }
        }
        drawFrame()
    }

    fun recenter() {
        followMe = true
        val s = state
        if (s?.position != null) {
            centerLat = s.position.lat
            centerLon = s.position.lon
        }
        recomputeDefaultZoom(s?.settings?.viewRadiusMi ?: 15)
        drawFrame()
    }

    fun focusStation(lat: Double, lon: Double) {
        followMe = false
        centerLat = lat
        centerLon = lon
        zoom = max(zoom, 12.0)
        drawFrame()
    }

    fun zoomBy(delta: Double) {
        zoom = (zoom + delta).coerceIn(3.0, 17.0)
        drawFrame()
    }

    private fun recomputeDefaultZoom(radiusMi: Int) {
        val sc = surfaceContainer ?: return
        val minDim = min(sc.width, sc.height).coerceAtLeast(320)
        val radiusMeters = radiusMi.coerceIn(1, 200) * 1609.344
        val latRef = state?.position?.lat ?: centerLat
        val cosLat = cos(Math.toRadians(latRef.coerceIn(-80.0, 80.0))).coerceAtLeast(0.2)
        // Fit ±radiusMi across ~82% of the smaller surface dimension
        val metersPerPx = (radiusMeters * 2.0) / (minDim * 0.82)
        val z = ln(156543.03392 * cosLat / metersPerPx) / ln(2.0)
        zoom = z.coerceIn(4.0, 16.0)
    }

    override fun onSurfaceAvailable(surfaceContainer: SurfaceContainer) {
        this.surfaceContainer = surfaceContainer
        if (followMe) {
            recomputeDefaultZoom(state?.settings?.viewRadiusMi ?: 15)
        }
        drawFrame()
    }

    override fun onSurfaceDestroyed(surfaceContainer: SurfaceContainer) {
        if (this.surfaceContainer == surfaceContainer) {
            this.surfaceContainer = null
            redrawScheduled = false
            mainHandler.removeCallbacks(redrawRunnable)
        }
    }

    override fun onVisibleAreaChanged(visibleArea: Rect) {
        this.visibleArea = visibleArea
        drawFrame()
    }

    override fun onStableAreaChanged(stableArea: Rect) {
        this.stableArea = stableArea
        drawFrame()
    }

    override fun onScroll(distanceX: Float, distanceY: Float) {
        followMe = false
        val scale = 256.0 * 2.0.pow(zoom)
        val worldX = lonToWorldX(centerLon) * scale + distanceX
        val worldY = latToWorldY(centerLat) * scale + distanceY
        centerLon = worldXToLon((worldX / scale).coerceIn(0.0, 1.0))
        centerLat = worldYToLat((worldY / scale).coerceIn(0.001, 0.999))
        drawFrame()
    }

    override fun onFling(velocityX: Float, velocityY: Float) {
        onScroll(-velocityX * 0.12f, -velocityY * 0.12f)
    }

    override fun onScale(focusX: Float, focusY: Float, scaleFactor: Float) {
        val dz = ln(scaleFactor.toDouble()) / ln(2.0)
        zoomBy(dz)
    }

    private fun drawFrame() {
        val sc = surfaceContainer ?: return
        val surface = sc.surface ?: return
        if (!surface.isValid) return
        val canvas: Canvas = try {
            surface.lockCanvas(null)
        } catch (_: Exception) {
            return
        }
        try {
            render(canvas, sc.width, sc.height)
        } finally {
            try {
                surface.unlockCanvasAndPost(canvas)
            } catch (_: Exception) {
            }
        }
    }

    private fun render(canvas: Canvas, width: Int, height: Int) {
        canvas.drawRect(0f, 0f, width.toFloat(), height.toFloat(), bgPaint)

        val tileZoom = floor(zoom).toInt().coerceIn(2, 17)
        val scale = 256.0 * 2.0.pow(zoom)
        val centerPxX = lonToWorldX(centerLon) * scale
        val centerPxY = latToWorldY(centerLat) * scale
        val topLeftX = centerPxX - width / 2.0
        val topLeftY = centerPxY - height / 2.0

        drawTacticalGrid(canvas, width, height, topLeftX, topLeftY)

        // Base OSM tiles
        drawTileLayer(
            canvas = canvas,
            width = width,
            height = height,
            topLeftX = topLeftX,
            topLeftY = topLeftY,
            tileZoom = tileZoom,
            urlTemplate = "https://tile.openstreetmap.org/{z}/{x}/{y}.png",
            cachePrefix = "osm",
            paint = baseTilePaint,
            maxNativeZoom = 19,
            diskCache = true,
        )

        // Weather radar overlay tiles
        val s = state
        val rf = s?.radarFrame
        if (s != null && s.settings.radarEnabled && rf != null && rf.url.contains("{z}")) {
            drawTileLayer(
                canvas = canvas,
                width = width,
                height = height,
                topLeftX = topLeftX,
                topLeftY = topLeftY,
                tileZoom = tileZoom.coerceAtMost(rf.maxNativeZoom),
                urlTemplate = rf.url,
                cachePrefix = "rad_${rf.product}_${rf.site}_${rf.timeSec}",
                paint = radarTilePaint,
                maxNativeZoom = rf.maxNativeZoom,
                diskCache = false,
            )
        }

        // Range rings around our station
        val myPos = s?.position
        val unitsMiles = s?.unitsMiles ?: true
        val radiusMi = s?.settings?.viewRadiusMi ?: 15
        if (myPos != null) {
            val myX = (lonToWorldX(myPos.lon) * scale - topLeftX).toFloat()
            val myY = (latToWorldY(myPos.lat) * scale - topLeftY).toFloat()
            val cosLat = cos(Math.toRadians(myPos.lat.coerceIn(-80.0, 80.0))).coerceAtLeast(0.2)
            val metersPerPx = 156543.03392 * cosLat / 2.0.pow(zoom)
            val outerPx = ((radiusMi * 1609.344) / metersPerPx).toFloat()
            if (outerPx in 25f..(max(width, height) * 2f)) {
                canvas.drawCircle(myX, myY, outerPx, ringPaint)
                canvas.drawCircle(myX, myY, outerPx * 0.5f, ringPaint)
                val ringLabel = CarBridge.formatRadiusLabel(radiusMi, unitsMiles)
                canvas.drawText(ringLabel, myX + 8f, myY - outerPx + 24f, ringTextPaint)
            }
        }

        // Heard station markers + non-overlapping callsign pills
        val placedLabels = mutableListOf<RectF>()
        for (st in stations) {
            val lat = st.lat ?: continue
            val lon = st.lon ?: continue
            val sx = (lonToWorldX(lon) * scale - topLeftX).toFloat()
            val sy = (latToWorldY(lat) * scale - topLeftY).toFloat()
            if (sx < -40 || sx > width + 40 || sy < -40 || sy > height + 40) continue

            stationPaint.color = when {
                st.unread > 0 -> Color.rgb(250, 204, 21)
                st.via == "rf" -> Color.rgb(34, 197, 94)
                else -> Color.rgb(148, 163, 184)
            }
            canvas.drawCircle(sx, sy, 11f, stationPaint)
            canvas.drawCircle(sx, sy, 11f, stationStrokePaint)

            val labelW = pillTextPaint.measureText(st.call) + 16f
            val labelH = 30f
            val box = RectF(sx - labelW / 2f, sy + 14f, sx + labelW / 2f, sy + 14f + labelH)
            if (placedLabels.none { RectF.intersects(it, box) }) {
                placedLabels.add(box)
                canvas.drawRoundRect(box, 8f, 8f, pillBgPaint)
                canvas.drawText(st.call, box.left + 8f, box.bottom - 7f, pillTextPaint)
            }
        }

        // Own station marker
        if (myPos != null) {
            val myX = (lonToWorldX(myPos.lon) * scale - topLeftX).toFloat()
            val myY = (latToWorldY(myPos.lat) * scale - topLeftY).toFloat()
            val path = Path().apply {
                moveTo(myX, myY - 16f)
                lineTo(myX - 12f, myY + 12f)
                lineTo(myX, myY + 6f)
                lineTo(myX + 12f, myY + 12f)
                close()
            }
            canvas.save()
            myPos.course?.let { canvas.rotate(it.toFloat(), myX, myY) }
            canvas.drawPath(path, meFillPaint)
            canvas.drawPath(path, stationStrokePaint)
            canvas.restore()
        }

        // Compact HUD pill inside stable/visible bounds
        drawHud(canvas, width, height, s, stations.size)
    }

    private fun drawTacticalGrid(
        canvas: Canvas,
        width: Int,
        height: Int,
        topLeftX: Double,
        topLeftY: Double,
    ) {
        val step = 128.0
        val startX = -((topLeftX % step + step) % step).toFloat()
        val startY = -((topLeftY % step + step) % step).toFloat()
        var x = startX
        while (x < width) {
            canvas.drawLine(x, 0f, x, height.toFloat(), gridPaint)
            x += step.toFloat()
        }
        var y = startY
        while (y < height) {
            canvas.drawLine(0f, y, width.toFloat(), y, gridPaint)
            y += step.toFloat()
        }
    }

    private fun drawTileLayer(
        canvas: Canvas,
        width: Int,
        height: Int,
        topLeftX: Double,
        topLeftY: Double,
        tileZoom: Int,
        urlTemplate: String,
        cachePrefix: String,
        paint: Paint,
        maxNativeZoom: Int,
        diskCache: Boolean,
    ) {
        val z = tileZoom.coerceIn(2, maxNativeZoom)
        val n = 1 shl z
        val tileSizePx = 256.0 * 2.0.pow(zoom - z)
        val minTx = floor(topLeftX / tileSizePx).toInt()
        val maxTx = floor((topLeftX + width) / tileSizePx).toInt()
        val minTy = floor(topLeftY / tileSizePx).toInt().coerceAtLeast(0)
        val maxTy = floor((topLeftY + height) / tileSizePx).toInt().coerceAtMost(n - 1)

        val dst = RectF()
        for (ty in minTy..maxTy) {
            for (txRaw in minTx..maxTx) {
                val tx = ((txRaw % n) + n) % n
                val key = "${cachePrefix}_${z}_${tx}_${ty}"
                val bmp = tileCache.get(key)
                if (bmp != null && !bmp.isRecycled) {
                    val left = (txRaw * tileSizePx - topLeftX).toFloat()
                    val top = (ty * tileSizePx - topLeftY).toFloat()
                    dst.set(left, top, left + tileSizePx.toFloat() + 1f, top + tileSizePx.toFloat() + 1f)
                    canvas.drawBitmap(bmp, null, dst, paint)
                } else {
                    val tileUrl = urlTemplate
                        .replace("{z}", z.toString())
                        .replace("{x}", tx.toString())
                        .replace("{y}", ty.toString())
                    fetchTileAsync(key, tileUrl, diskCache)
                }
            }
        }
    }

    private fun scheduleRedraw() {
        if (redrawScheduled) return
        redrawScheduled = true
        mainHandler.postDelayed(redrawRunnable, 100L)
    }

    private fun fetchTileAsync(key: String, urlStr: String, diskCache: Boolean) {
        val nowMs = System.currentTimeMillis()
        if (nowMs < (failedUntil[key] ?: 0L)) return
        if (!inFlight.add(key)) return
        CarBridge.executor.execute {
            try {
                val diskFile = if (diskCache) File(tileDir, "$key.png") else null
                var bmp: Bitmap? = null
                if (diskFile != null && diskFile.isFile && System.currentTimeMillis() - diskFile.lastModified() < 7 * 86400_000L) {
                    bmp = BitmapFactory.decodeFile(diskFile.absolutePath)
                }
                if (bmp == null) {
                    val conn = (URL(urlStr).openConnection() as HttpURLConnection).apply {
                        connectTimeout = 5000
                        readTimeout = 7000
                        setRequestProperty("User-Agent", "aprs-kiss-android-auto/1.0")
                    }
                    try {
                        if (conn.responseCode == 200) {
                            val bytes = conn.inputStream.use { it.readBytes() }
                            bmp = BitmapFactory.decodeByteArray(bytes, 0, bytes.size)
                            if (bmp != null && diskFile != null) {
                                try {
                                    diskFile.writeBytes(bytes)
                                } catch (_: Exception) {
                                }
                            }
                        }
                    } finally {
                        conn.disconnect()
                    }
                }
                if (bmp != null) {
                    failedUntil.remove(key)
                    tileCache.put(key, bmp)
                    scheduleRedraw()
                } else {
                    if (failedUntil.size > 500) {
                        failedUntil.clear()
                    }
                    failedUntil[key] = System.currentTimeMillis() + TILE_RETRY_COOLDOWN_MS
                }
            } catch (_: Exception) {
                if (failedUntil.size > 500) {
                    failedUntil.clear()
                }
                failedUntil[key] = System.currentTimeMillis() + TILE_RETRY_COOLDOWN_MS
            } finally {
                inFlight.remove(key)
            }
        }
    }

    private fun drawHud(canvas: Canvas, width: Int, height: Int, state: CarState?, count: Int) {
        val safe = stableArea ?: visibleArea ?: Rect(16, 16, width - 16, height - 16)
        val radiusText = CarBridge.formatRadiusLabel(
            state?.settings?.viewRadiusMi ?: 15,
            state?.unitsMiles ?: true,
        )
        val parts = mutableListOf(radiusText, "$count stn")
        val rf = state?.radarFrame
        if (state?.settings?.radarEnabled == true) {
            if (rf != null) {
                val hhmm = SimpleDateFormat("HH:mm", Locale.getDefault()).format(Date(rf.timeSec * 1000L))
                parts.add("${rf.credit} $hhmm")
            } else {
                parts.add("Radar…")
            }
        }
        val text = parts.joinToString(" · ")
        val tw = hudTextPaint.measureText(text)
        val padX = 16f
        val boxH = 38f
        val left = (safe.left + 12f).coerceAtMost(width - tw - padX * 2 - 12f)
        val top = (safe.bottom - boxH - 12f).coerceAtLeast(safe.top + 12f)
        val rect = RectF(left, top, left + tw + padX * 2, top + boxH)
        canvas.drawRoundRect(rect, 12f, 12f, hudBgPaint)
        canvas.drawText(text, left + padX, top + 27f, hudTextPaint)
    }

    private fun lonToWorldX(lon: Double): Double = (lon + 180.0) / 360.0

    private fun latToWorldY(lat: Double): Double {
        val clamped = lat.coerceIn(-85.0511, 85.0511)
        val rad = Math.toRadians(clamped)
        return (1.0 - asinh(tan(rad)) / PI) / 2.0
    }

    private fun worldXToLon(x: Double): Double = x * 360.0 - 180.0

    private fun worldYToLat(y: Double): Double {
        val n = PI - 2.0 * PI * y
        return Math.toDegrees(kotlin.math.atan(sinh(n)))
    }
}
