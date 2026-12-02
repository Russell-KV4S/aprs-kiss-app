package __APP_PACKAGE__.car

import androidx.car.app.CarContext
import androidx.car.app.Screen
import androidx.car.app.constraints.ConstraintManager
import androidx.car.app.model.Action
import androidx.car.app.model.ActionStrip
import androidx.car.app.model.CarColor
import androidx.car.app.model.CarIcon
import androidx.car.app.model.Template
import androidx.car.app.navigation.model.NavigationTemplate
import androidx.core.graphics.drawable.IconCompat
import androidx.lifecycle.DefaultLifecycleObserver
import androidx.lifecycle.LifecycleOwner

internal fun carIcon(context: CarContext, drawableName: String): CarIcon? {
    val id = context.resources.getIdentifier(drawableName, "drawable", context.packageName)
    if (id == 0) return null
    return CarIcon.Builder(IconCompat.createWithResource(context, id)).build()
}

internal fun listLimit(context: CarContext, fallback: Int = 6): Int {
    if (context.carAppApiLevel < 2) return fallback
    return try {
        context.getCarService(ConstraintManager::class.java)
            .getContentLimit(ConstraintManager.CONTENT_LIMIT_TYPE_LIST)
            .coerceAtLeast(1)
    } catch (_: Exception) {
        fallback
    }
}

class CarMapScreen(
    carContext: CarContext,
    private val renderer: AprsMapSurfaceRenderer,
) : Screen(carContext), DefaultLifecycleObserver {

    @Volatile
    private var state: CarState? = null

    @Volatile
    private var stations: List<CarStation> = emptyList()

    private val listener: (String) -> Unit = { refreshAsync() }

    init {
        lifecycle.addObserver(this)
    }

    override fun onStart(owner: LifecycleOwner) {
        CarBridge.addListener(listener)
        refreshAsync()
    }

    override fun onStop(owner: LifecycleOwner) {
        CarBridge.removeListener(listener)
    }

    private fun refreshAsync() {
        CarBridge.executor.execute {
            val s = CarBridge.fetchState(carContext)
            val st = CarBridge.fetchStations(carContext, s?.settings?.stationsSort ?: "time", 100)
            state = s
            stations = st
            CarBridge.runOnMain {
                renderer.updateData(s, st)
                invalidate()
            }
        }
    }

    override fun onGetTemplate(): Template {
        val s = state
        val unread = s?.unreadTotal ?: 0
        val msgTitle = if (unread > 0) "Msgs ($unread)" else "Msgs"

        val actionStrip = ActionStrip.Builder()
            .addAction(
                Action.Builder()
                    .setTitle("Stations")
                    .apply { carIcon(carContext, "ic_car_stations")?.let { setIcon(it) } }
                    .setOnClickListener {
                        screenManager.push(CarStationsScreen(carContext, renderer))
                    }
                    .build()
            )
            .addAction(
                Action.Builder()
                    .setTitle(msgTitle)
                    .apply {
                        carIcon(carContext, "ic_car_messages")?.let { setIcon(it) }
                        if (unread > 0) setBackgroundColor(CarColor.PRIMARY)
                    }
                    .setOnClickListener {
                        screenManager.push(CarMessagesScreen(carContext, renderer))
                    }
                    .build()
            )
            .addAction(
                Action.Builder()
                    .apply {
                        carIcon(carContext, "ic_car_radar")?.let { setIcon(it) }
                        if (unread == 0 && s?.settings?.radarEnabled == true) setBackgroundColor(CarColor.PRIMARY)
                    }
                    .setOnClickListener {
                        screenManager.push(CarRadarScreen(carContext))
                    }
                    .build()
            )
            .addAction(
                Action.Builder()
                    .apply { carIcon(carContext, "ic_car_settings")?.let { setIcon(it) } }
                    .setOnClickListener {
                        screenManager.push(CarSettingsScreen(carContext))
                    }
                    .build()
            )
            .build()

        val mapActionStrip = ActionStrip.Builder()
            .addAction(Action.PAN)
            .addAction(
                Action.Builder()
                    .apply { carIcon(carContext, "ic_car_zoom_in")?.let { setIcon(it) } }
                    .setOnClickListener { renderer.zoomBy(1.0) }
                    .build()
            )
            .addAction(
                Action.Builder()
                    .apply { carIcon(carContext, "ic_car_zoom_out")?.let { setIcon(it) } }
                    .setOnClickListener { renderer.zoomBy(-1.0) }
                    .build()
            )
            .addAction(
                Action.Builder()
                    .apply { carIcon(carContext, "ic_car_recenter")?.let { setIcon(it) } }
                    .setOnClickListener { renderer.recenter() }
                    .build()
            )
            .build()

        return NavigationTemplate.Builder()
            .setActionStrip(actionStrip)
            .setMapActionStrip(mapActionStrip)
            .build()
    }
}
