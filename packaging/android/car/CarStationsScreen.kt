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

class CarStationsScreen(
    carContext: CarContext,
    private val renderer: AprsMapSurfaceRenderer,
) : Screen(carContext), DefaultLifecycleObserver {

    @Volatile
    private var sort: String = "time"

    @Volatile
    private var unitsMiles: Boolean = true

    @Volatile
    private var stations: List<CarStation> = emptyList()

    @Volatile
    private var loading: Boolean = true

    private val listener: (String) -> Unit = { loadAsync() }

    init {
        lifecycle.addObserver(this)
    }

    override fun onStart(owner: LifecycleOwner) {
        CarBridge.addListener(listener)
        loadAsync(useSavedSort = true)
    }

    override fun onStop(owner: LifecycleOwner) {
        CarBridge.removeListener(listener)
    }

    private fun loadAsync(useSavedSort: Boolean = false) {
        CarBridge.executor.execute {
            val s = CarBridge.fetchState(carContext)
            if (s != null) {
                unitsMiles = s.unitsMiles
                if (useSavedSort) {
                    sort = s.settings.stationsSort
                }
            }
            stations = CarBridge.fetchStations(carContext, sort, 100)
            loading = false
            CarBridge.runOnMain { invalidate() }
        }
    }

    private fun toggleSort() {
        sort = if (sort == "time") "distance" else "time"
        loading = true
        invalidate()
        CarBridge.executor.execute {
            CarBridge.updateSettings(carContext, stationsSort = sort)
            stations = CarBridge.fetchStations(carContext, sort, 100)
            loading = false
            CarBridge.runOnMain { invalidate() }
        }
    }

    override fun onGetTemplate(): Template {
        val toggleTitle = if (sort == "time") "By: Recent" else "By: Closest"
        val actionStrip = ActionStrip.Builder()
            .addAction(
                Action.Builder()
                    .setTitle(toggleTitle)
                    .apply { carIcon(carContext, "ic_car_sort")?.let { setIcon(it) } }
                    .setOnClickListener { toggleSort() }
                    .build()
            )
            .build()

        val builder = ListTemplate.Builder()
            .setTitle("Heard Stations")
            .setHeaderAction(Action.BACK)
            .setActionStrip(actionStrip)

        if (loading && stations.isEmpty()) {
            return builder.setLoading(true).build()
        }

        val limit = listLimit(carContext)
        val listBuilder = ItemList.Builder()
            .setNoItemsMessage("No stations heard yet.")

        for (st in stations.take(limit)) {
            val parts = mutableListOf<String>()
            val dist = CarBridge.formatDistance(st.distanceKm, unitsMiles)
            if (dist.isNotEmpty()) {
                parts.add(if (st.bearing != null) "$dist ${st.bearing}" else dist)
            }
            parts.add(CarBridge.formatAge(st.ageSec))
            parts.add(if (st.via == "rf") "RF" else "IS")
            if (st.comment.isNotBlank()) {
                parts.add(st.comment.take(40))
            }
            val title = if (st.unread > 0) "${st.call} (${st.unread} new)" else st.call
            listBuilder.addItem(
                Row.Builder()
                    .setTitle(title)
                    .addText(parts.joinToString(" · "))
                    .setBrowsable(true)
                    .setOnClickListener {
                        screenManager.push(CarStationDetailScreen(carContext, st, unitsMiles, renderer))
                    }
                    .build()
            )
        }

        return builder.setSingleList(listBuilder.build()).build()
    }
}
