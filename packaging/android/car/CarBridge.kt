package __APP_PACKAGE__.car

import android.content.Context
import android.os.Handler
import android.os.Looper
import org.json.JSONArray
import org.json.JSONObject
import java.io.File
import java.net.HttpURLConnection
import java.net.URL
import java.net.URLEncoder
import java.util.concurrent.CopyOnWriteArraySet
import java.util.concurrent.ExecutorService
import java.util.concurrent.Executors
import kotlin.math.roundToInt

data class CarSettings(
    val viewRadiusMi: Int = 15,
    val radarEnabled: Boolean = false,
    val radarProduct: String = "n0q",
    val stationsSort: String = "time",
    val quickMessages: List<String> = listOf("73!", "QSL", "On my way", "Monitoring"),
)

data class RadarProductInfo(
    val id: String,
    val name: String,
    val shortName: String,
    val singleSite: Boolean,
)

data class RadarFrameInfo(
    val source: String,
    val url: String,
    val timeSec: Long,
    val credit: String,
    val maxNativeZoom: Int,
    val product: String,
    val site: String,
)

data class CarPosition(
    val lat: Double,
    val lon: Double,
    val course: Double?,
    val speedKmh: Double?,
)

data class CarConversation(
    val call: String,
    val lastText: String,
    val lastTime: Long,
    val direction: String,
    val unread: Int,
    val distanceKm: Double?,
    val bearing: String?,
)

data class CarStation(
    val call: String,
    val lat: Double?,
    val lon: Double?,
    val lastHeard: Long,
    val ageSec: Int,
    val distanceKm: Double?,
    val bearing: String?,
    val via: String,
    val symbolTable: String,
    val symbol: String,
    val comment: String,
    val speedKmh: Double?,
    val course: Double?,
    val tempC: Double?,
    val unread: Int,
)

data class CarMessage(
    val direction: String,
    val from: String,
    val to: String,
    val text: String,
    val timeSec: Long,
    val state: String?,
    val via: String?,
)

data class CarThread(
    val call: String,
    val lat: Double?,
    val lon: Double?,
    val distanceKm: Double?,
    val bearing: String?,
    val quickMessages: List<String>,
    val messages: List<CarMessage>,
)

data class CarState(
    val callsign: String,
    val txEnabled: Boolean,
    val connected: Boolean,
    val position: CarPosition?,
    val unitsMiles: Boolean,
    val settings: CarSettings,
    val radarProducts: List<RadarProductInfo>,
    val radarFrame: RadarFrameInfo?,
    val unreadTotal: Int,
    val conversations: List<CarConversation>,
)

object CarBridge {
    private const val BRIDGE_FILE = "car_bridge.json"
    private const val KM_PER_MI = 1.609344

    @Volatile
    private var port: Int = 0

    @Volatile
    private var token: String = ""

    @Volatile
    private var pendingOpenCall: String? = null

    private val mainHandler = Handler(Looper.getMainLooper())
    private val listeners = CopyOnWriteArraySet<(String) -> Unit>()
    private val MESSAGE_REASONS = setOf(
        "message", "aprs_message", "acked", "message_sent", "mark_read", "configured", "config",
    )
    val executor: ExecutorService = Executors.newFixedThreadPool(4)

    @JvmStatic
    fun configure(bridgePort: Int, bridgeToken: String) {
        port = bridgePort
        token = bridgeToken
        notifyChanged("configured")
    }

    @JvmStatic
    fun hasListeners(): Boolean = listeners.isNotEmpty()

    fun isMessageReason(reason: String): Boolean = reason in MESSAGE_REASONS

    @JvmStatic
    fun notifyChanged(reason: String) {
        if (listeners.isEmpty()) return
        mainHandler.post {
            for (listener in listeners) {
                listener(reason)
            }
        }
    }

    @JvmStatic
    fun setPendingOpenCall(call: String?) {
        val cleaned = call?.trim()?.uppercase()?.takeIf { it.isNotEmpty() }
        if (cleaned != null) {
            pendingOpenCall = cleaned
        }
    }

    @JvmStatic
    fun takePendingOpenCall(): String? {
        val value = pendingOpenCall
        pendingOpenCall = null
        return value
    }

    fun addListener(listener: (String) -> Unit) {
        listeners.add(listener)
    }

    fun removeListener(listener: (String) -> Unit) {
        listeners.remove(listener)
    }

    fun runOnMain(block: () -> Unit) {
        if (Looper.myLooper() == Looper.getMainLooper()) {
            block()
        } else {
            mainHandler.post(block)
        }
    }

    private fun ensureCredentials(context: Context): Boolean {
        if (port > 0 && token.isNotEmpty()) return true
        val candidates = mutableListOf<File>()
        context.filesDir?.let { files ->
            candidates.add(File(files, BRIDGE_FILE))
            candidates.add(File(files, "flet/$BRIDGE_FILE"))
            files.parentFile?.let { parent ->
                candidates.add(File(parent, "app_flutter/$BRIDGE_FILE"))
                candidates.add(File(parent, "files/$BRIDGE_FILE"))
            }
        }
        for (file in candidates) {
            if (!file.isFile) continue
            try {
                val obj = JSONObject(file.readText(Charsets.UTF_8))
                val p = obj.optInt("port", 0)
                val t = obj.optString("token", "")
                if (p > 0 && t.isNotEmpty()) {
                    port = p
                    token = t
                    return true
                }
            } catch (_: Exception) {
            }
        }
        return false
    }

    private fun request(
        context: Context,
        method: String,
        path: String,
        body: JSONObject? = null,
    ): Pair<Int, JSONObject> {
        if (!ensureCredentials(context)) {
            return 503 to JSONObject().put("error", "App engine is not running yet")
        }
        val url = URL("http://127.0.0.1:$port$path")
        val conn = (url.openConnection() as HttpURLConnection).apply {
            requestMethod = method
            connectTimeout = 5000
            readTimeout = 12000
            setRequestProperty("Authorization", "Bearer $token")
            setRequestProperty("Accept", "application/json")
            if (body != null) {
                doOutput = true
                setRequestProperty("Content-Type", "application/json; charset=utf-8")
            }
        }
        return try {
            if (body != null) {
                conn.outputStream.use { it.write(body.toString().toByteArray(Charsets.UTF_8)) }
            }
            val code = conn.responseCode
            val stream = if (code in 200..299) conn.inputStream else conn.errorStream
            val text = stream?.bufferedReader(Charsets.UTF_8)?.use { it.readText() } ?: "{}"
            val json = try {
                JSONObject(text)
            } catch (_: Exception) {
                JSONObject().put("error", text)
            }
            code to json
        } finally {
            conn.disconnect()
        }
    }

    fun fetchState(context: Context): CarState? {
        val (code, obj) = request(context, "GET", "/car/v1/state")
        if (code !in 200..299) return null
        val posObj = obj.optJSONObject("position")
        val pos = if (posObj != null) {
            CarPosition(
                lat = posObj.getDouble("lat"),
                lon = posObj.getDouble("lon"),
                course = if (posObj.isNull("course")) null else posObj.optDouble("course"),
                speedKmh = if (posObj.isNull("speed_kmh")) null else posObj.optDouble("speed_kmh"),
            )
        } else {
            null
        }
        val settingsObj = obj.optJSONObject("settings") ?: JSONObject()
        val qArr = settingsObj.optJSONArray("quick_messages") ?: JSONArray()
        val quick = (0 until qArr.length()).mapNotNull { qArr.optString(it).takeIf { s -> s.isNotBlank() } }
        val settings = CarSettings(
            viewRadiusMi = settingsObj.optInt("view_radius_mi", 15),
            radarEnabled = settingsObj.optBoolean("radar_enabled", false),
            radarProduct = settingsObj.optString("radar_product", "n0q"),
            stationsSort = settingsObj.optString("stations_sort", "time"),
            quickMessages = quick,
        )
        val prodArr = obj.optJSONArray("radar_products") ?: JSONArray()
        val products = (0 until prodArr.length()).mapNotNull { idx ->
            val p = prodArr.optJSONObject(idx) ?: return@mapNotNull null
            RadarProductInfo(
                id = p.optString("id"),
                name = p.optString("name"),
                shortName = p.optString("short"),
                singleSite = p.optBoolean("single_site", false),
            )
        }
        val rfObj = obj.optJSONObject("radar_frame")
        val radarFrame = if (rfObj != null) {
            RadarFrameInfo(
                source = rfObj.optString("source"),
                url = rfObj.optString("url"),
                timeSec = rfObj.optDouble("time", 0.0).toLong(),
                credit = rfObj.optString("credit"),
                maxNativeZoom = rfObj.optInt("max_native_zoom", 19),
                product = rfObj.optString("product", "n0q"),
                site = rfObj.optString("site", ""),
            )
        } else {
            null
        }
        val convArr = obj.optJSONArray("conversations") ?: JSONArray()
        val convs = (0 until convArr.length()).mapNotNull { idx ->
            val c = convArr.optJSONObject(idx) ?: return@mapNotNull null
            CarConversation(
                call = c.optString("call"),
                lastText = c.optString("last_text"),
                lastTime = c.optDouble("last_time", 0.0).toLong(),
                direction = c.optString("direction", "in"),
                unread = c.optInt("unread", 0),
                distanceKm = if (c.isNull("distance_km")) null else c.optDouble("distance_km"),
                bearing = c.optString("bearing").takeIf { !c.isNull("bearing") && it.isNotEmpty() },
            )
        }
        return CarState(
            callsign = obj.optString("callsign", "NOCALL"),
            txEnabled = obj.optBoolean("tx_enabled", false),
            connected = obj.optBoolean("connected", false),
            position = pos,
            unitsMiles = obj.optBoolean("units_miles", true),
            settings = settings,
            radarProducts = products,
            radarFrame = radarFrame,
            unreadTotal = obj.optInt("unread_total", 0),
            conversations = convs,
        )
    }

    fun fetchStations(context: Context, sort: String = "time", limit: Int = 100): List<CarStation> {
        val s = if (sort == "distance") "distance" else "time"
        val (code, obj) = request(context, "GET", "/car/v1/stations?sort=$s&limit=$limit")
        if (code !in 200..299) return emptyList()
        val arr = obj.optJSONArray("stations") ?: return emptyList()
        return (0 until arr.length()).mapNotNull { idx ->
            val st = arr.optJSONObject(idx) ?: return@mapNotNull null
            CarStation(
                call = st.optString("call"),
                lat = if (st.isNull("lat")) null else st.optDouble("lat"),
                lon = if (st.isNull("lon")) null else st.optDouble("lon"),
                lastHeard = st.optDouble("last_heard", 0.0).toLong(),
                ageSec = st.optInt("age_sec", 0),
                distanceKm = if (st.isNull("distance_km")) null else st.optDouble("distance_km"),
                bearing = st.optString("bearing").takeIf { !st.isNull("bearing") && it.isNotEmpty() },
                via = st.optString("via", "rf"),
                symbolTable = st.optString("symbol_table", "/"),
                symbol = st.optString("symbol", "-"),
                comment = st.optString("comment", ""),
                speedKmh = if (st.isNull("speed_kmh")) null else st.optDouble("speed_kmh"),
                course = if (st.isNull("course")) null else st.optDouble("course"),
                tempC = if (st.isNull("temp_c")) null else st.optDouble("temp_c"),
                unread = st.optInt("unread", 0),
            )
        }
    }

    fun fetchMessages(context: Context, call: String): CarThread? {
        val enc = URLEncoder.encode(call.trim().uppercase(), "UTF-8")
        val (code, obj) = request(context, "GET", "/car/v1/messages/$enc")
        if (code !in 200..299) return null
        val qArr = obj.optJSONArray("quick_messages") ?: JSONArray()
        val quick = (0 until qArr.length()).mapNotNull { qArr.optString(it).takeIf { s -> s.isNotBlank() } }
        val mArr = obj.optJSONArray("messages") ?: JSONArray()
        val msgs = (0 until mArr.length()).mapNotNull { idx ->
            val m = mArr.optJSONObject(idx) ?: return@mapNotNull null
            CarMessage(
                direction = m.optString("direction", "in"),
                from = m.optString("from"),
                to = m.optString("to"),
                text = m.optString("text"),
                timeSec = m.optDouble("time", 0.0).toLong(),
                state = m.optString("state").takeIf { !m.isNull("state") && it.isNotEmpty() },
                via = m.optString("via").takeIf { !m.isNull("via") && it.isNotEmpty() },
            )
        }
        return CarThread(
            call = obj.optString("call", call.uppercase()),
            lat = if (obj.isNull("lat")) null else obj.optDouble("lat"),
            lon = if (obj.isNull("lon")) null else obj.optDouble("lon"),
            distanceKm = if (obj.isNull("distance_km")) null else obj.optDouble("distance_km"),
            bearing = obj.optString("bearing").takeIf { !obj.isNull("bearing") && it.isNotEmpty() },
            quickMessages = quick,
            messages = msgs,
        )
    }

    fun sendMessage(context: Context, to: String, text: String): Pair<Boolean, String> {
        val body = JSONObject().put("to", to.trim().uppercase()).put("text", text.trim())
        val (code, obj) = request(context, "POST", "/car/v1/messages/send", body)
        return if (code in 200..299) {
            true to "Sent"
        } else {
            false to obj.optString("error", "Send failed ($code)")
        }
    }

    fun markRead(context: Context, call: String): Boolean {
        val body = JSONObject().put("call", call.trim().uppercase())
        val (code, _) = request(context, "POST", "/car/v1/messages/mark_read", body)
        return code in 200..299
    }

    fun updateSettings(
        context: Context,
        viewRadiusMi: Int? = null,
        radarEnabled: Boolean? = null,
        radarProduct: String? = null,
        stationsSort: String? = null,
    ): Boolean {
        val body = JSONObject()
        if (viewRadiusMi != null) body.put("view_radius_mi", viewRadiusMi)
        if (radarEnabled != null) body.put("radar_enabled", radarEnabled)
        if (radarProduct != null) body.put("radar_product", radarProduct)
        if (stationsSort != null) body.put("stations_sort", stationsSort)
        val (code, _) = request(context, "PATCH", "/car/v1/settings", body)
        return code in 200..299
    }

    fun formatDistance(km: Double?, unitsMiles: Boolean): String {
        if (km == null) return ""
        return if (unitsMiles) {
            val mi = km / KM_PER_MI
            if (mi < 10.0) String.format("%.1f mi", mi) else "${mi.roundToInt()} mi"
        } else {
            if (km < 10.0) String.format("%.1f km", km) else "${km.roundToInt()} km"
        }
    }

    fun formatRadiusLabel(radiusMi: Int, unitsMiles: Boolean): String {
        return if (unitsMiles) {
            "$radiusMi mi"
        } else {
            "${(radiusMi * KM_PER_MI).roundToInt()} km"
        }
    }

    fun formatAge(ageSec: Int): String {
        return when {
            ageSec < 60 -> "${ageSec}s"
            ageSec < 3600 -> "${ageSec / 60}m"
            ageSec < 86400 -> "${ageSec / 3600}h"
            else -> "${ageSec / 86400}d"
        }
    }
}
