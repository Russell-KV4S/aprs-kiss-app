package __APP_PACKAGE__.car

import androidx.car.app.CarContext
import androidx.car.app.CarToast
import androidx.car.app.Screen
import androidx.car.app.model.Action
import androidx.car.app.model.ActionStrip
import androidx.car.app.model.ItemList
import androidx.car.app.model.ListTemplate
import androidx.car.app.model.Row
import androidx.car.app.model.SectionedItemList
import androidx.car.app.model.Template
import androidx.lifecycle.DefaultLifecycleObserver
import androidx.lifecycle.LifecycleOwner
import java.text.SimpleDateFormat
import java.util.Date
import java.util.Locale

class CarChatScreen(
    carContext: CarContext,
    private val call: String,
) : Screen(carContext), DefaultLifecycleObserver {

    @Volatile
    private var thread: CarThread? = null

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
        loadAsync(markRead = true)
    }

    override fun onStop(owner: LifecycleOwner) {
        CarBridge.removeListener(listener)
    }

    private fun loadAsync(markRead: Boolean = false) {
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
                if (markRead) {
                    CarBridge.markRead(carContext, call)
                }
                thread = CarBridge.fetchMessages(carContext, call)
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

    private fun sendQuick(text: String) {
        CarBridge.executor.execute {
            val (ok, err) = CarBridge.sendMessage(carContext, call, text)
            if (ok) {
                thread = CarBridge.fetchMessages(carContext, call)
            }
            CarBridge.runOnMain {
                if (ok) {
                    CarToast.makeText(carContext, "Sent to $call", CarToast.LENGTH_SHORT).show()
                } else {
                    CarToast.makeText(carContext, err, CarToast.LENGTH_LONG).show()
                }
                invalidate()
            }
        }
    }

    override fun onGetTemplate(): Template {
        val actionStrip = ActionStrip.Builder()
            .addAction(
                Action.Builder()
                    .setTitle("Voice Reply")
                    .apply { carIcon(carContext, "ic_car_mic")?.let { setIcon(it) } }
                    .setOnClickListener {
                        screenManager.push(CarComposeScreen(carContext, call, thread?.quickMessages ?: emptyList()))
                    }
                    .build()
            )
            .build()

        val builder = ListTemplate.Builder()
            .setTitle(call)
            .setHeaderAction(Action.BACK)
            .setActionStrip(actionStrip)

        val t = thread
        if (loading && t == null) {
            return builder.setLoading(true).build()
        }

        val limit = listLimit(carContext)
        val quick = t?.quickMessages ?: listOf("73!", "QSL / Roger", "On my way")
        val msgs = t?.messages?.asReversed() ?: emptyList()

        val quickCount = if (msgs.isEmpty()) minOf(quick.size, limit) else minOf(quick.size, maxOf(2, limit / 2))
        val msgCount = (limit - quickCount).coerceAtLeast(0)

        val quickList = ItemList.Builder()
        for (q in quick.take(quickCount)) {
            quickList.addItem(
                Row.Builder()
                    .setTitle("Send: $q")
                    .setOnClickListener { sendQuick(q) }
                    .build()
            )
        }
        builder.addSectionedList(SectionedItemList.create(quickList.build(), "Quick Reply"))

        if (msgCount > 0) {
            val msgList = ItemList.Builder()
                .setNoItemsMessage("No messages with $call yet. Tap Voice Reply or Quick Reply.")
            val fmt = SimpleDateFormat("HH:mm", Locale.getDefault())
            for (m in msgs.take(msgCount)) {
                val who = if (m.direction == "out") "You" else m.from
                val timeStr = if (m.timeSec > 0) fmt.format(Date(m.timeSec * 1000L)) else ""
                val stateStr = m.state?.let { " · $it" } ?: ""
                msgList.addItem(
                    Row.Builder()
                        .setTitle("$who ($timeStr$stateStr)")
                        .addText(m.text)
                        .build()
                )
            }
            builder.addSectionedList(SectionedItemList.create(msgList.build(), "Recent Messages"))
        }

        return builder.build()
    }
}
