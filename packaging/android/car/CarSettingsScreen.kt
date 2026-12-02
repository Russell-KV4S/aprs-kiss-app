package __APP_PACKAGE__.car

import androidx.car.app.CarContext
import androidx.car.app.Screen
import androidx.car.app.model.Action
import androidx.car.app.model.ItemList
import androidx.car.app.model.ListTemplate
import androidx.car.app.model.Row
import androidx.car.app.model.Template
import androidx.lifecycle.DefaultLifecycleObserver
import androidx.lifecycle.LifecycleOwner

class CarSettingsScreen(carContext: CarContext) : Screen(carContext), DefaultLifecycleObserver {

    @Volatile
    private var state: CarState? = null

    @Volatile
    private var loading: Boolean = true

    init {
        lifecycle.addObserver(this)
    }

    override fun onStart(owner: LifecycleOwner) {
        CarBridge.executor.execute {
            state = CarBridge.fetchState(carContext)
            loading = false
            CarBridge.runOnMain { invalidate() }
        }
    }

    private fun pickRadius(radiusMi: Int) {
        CarBridge.executor.execute {
            CarBridge.updateSettings(carContext, viewRadiusMi = radiusMi)
            CarBridge.runOnMain { screenManager.pop() }
        }
    }

    override fun onGetTemplate(): Template {
        val builder = ListTemplate.Builder()
            .setTitle("Map View Distance")
            .setHeaderAction(Action.BACK)

        val s = state
        if (loading && s == null) {
            return builder.setLoading(true).build()
        }

        val current = s?.settings?.viewRadiusMi ?: 15
        val unitsMiles = s?.unitsMiles ?: true
        val options = listOf(5, 10, 15, 20, 30, 50)
        val limit = listLimit(carContext, fallback = 6)

        val listBuilder = ItemList.Builder()
        for (mi in options.take(limit)) {
            val label = CarBridge.formatRadiusLabel(mi, unitsMiles)
            val title = if (mi == current) "✓ $label" else label
            listBuilder.addItem(
                Row.Builder()
                    .setTitle(title)
                    .addText("Show ~$label around your station")
                    .setOnClickListener { pickRadius(mi) }
                    .build()
            )
        }

        return builder.setSingleList(listBuilder.build()).build()
    }
}
