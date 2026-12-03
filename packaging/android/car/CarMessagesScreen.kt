package __APP_PACKAGE__.car

import androidx.car.app.CarContext
import androidx.car.app.Screen
import androidx.car.app.model.Action
import androidx.car.app.model.ActionStrip
import androidx.car.app.model.ItemList
import androidx.car.app.model.ListTemplate
import androidx.car.app.model.Row
import androidx.car.app.model.Template
import androidx.lifecycle.DefaultLifecycleObserver
import androidx.lifecycle.LifecycleOwner
import java.text.SimpleDateFormat
import java.util.Date
import java.util.Locale

class CarMessagesScreen(
    carContext: CarContext,
    private val renderer: AprsMapSurfaceRenderer,
) : Screen(carContext), DefaultLifecycleObserver {

    @Volatile
    private var state: CarState? = null

    @Volatile
    private var loading: Boolean = true

    @Volatile
    private var refreshing: Boolean = false

    @Volatile
    private var pendingRefresh: Boolean = false

    private val listener: (String) -> Unit = { reason ->
        if (CarBridge.isMessageReason(reason)) {
            loadAsync()
        }
    }

    init {
        lifecycle.addObserver(this)
    }

    override fun onStart(owner: LifecycleOwner) {
        CarBridge.addListener(listener)
        loadAsync()
    }

    override fun onStop(owner: LifecycleOwner) {
        CarBridge.removeListener(listener)
    }

    private fun loadAsync() {
        synchronized(this) {
            if (refreshing) {
                pendingRefresh = true
                return
            }
            refreshing = true
            pendingRefresh = false
        }
        CarBridge.executor.execute {
            try {
                state = CarBridge.fetchState(carContext)
                loading = false
                CarBridge.runOnMain { invalidate() }
            } finally {
                val again = synchronized(this) {
                    refreshing = false
                    val p = pendingRefresh
                    pendingRefresh = false
                    p
                }
                if (again) {
                    loadAsync()
                }
            }
        }
    }

    override fun onGetTemplate(): Template {
        val actionStrip = ActionStrip.Builder()
            .addAction(
                Action.Builder()
                    .setTitle("New from Stations")
                    .apply { carIcon(carContext, "ic_car_stations")?.let { setIcon(it) } }
                    .setOnClickListener {
                        screenManager.push(CarStationsScreen(carContext, renderer))
                    }
                    .build()
            )
            .build()

        val builder = ListTemplate.Builder()
            .setTitle("Messages")
            .setHeaderAction(Action.BACK)
            .setActionStrip(actionStrip)

        val s = state
        if (loading && s == null) {
            return builder.setLoading(true).build()
        }

        val limit = listLimit(carContext)
        val convs = s?.conversations ?: emptyList()
        val listBuilder = ItemList.Builder()
            .setNoItemsMessage("No conversations yet. Pick a station to start a chat.")

        val fmt = SimpleDateFormat("HH:mm", Locale.getDefault())
        for (c in convs.take(limit)) {
            val title = if (c.unread > 0) "${c.call} (${c.unread} unread)" else c.call
            val prefix = if (c.direction == "out") "You: " else ""
            val timeStr = if (c.lastTime > 0) fmt.format(Date(c.lastTime * 1000L)) else ""
            val sub = buildString {
                if (timeStr.isNotEmpty()) append("$timeStr · ")
                append(prefix)
                append(c.lastText)
            }
            listBuilder.addItem(
                Row.Builder()
                    .setTitle(title)
                    .addText(sub)
                    .setBrowsable(true)
                    .setOnClickListener {
                        screenManager.push(CarChatScreen(carContext, c.call))
                    }
                    .build()
            )
        }

        return builder.setSingleList(listBuilder.build()).build()
    }
}
