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

class CarRadarScreen(carContext: CarContext) : Screen(carContext), DefaultLifecycleObserver {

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

    private fun pick(enabled: Boolean, product: String? = null) {
        CarBridge.executor.execute {
            CarBridge.updateSettings(carContext, radarEnabled = enabled, radarProduct = product)
            CarBridge.runOnMain { screenManager.pop() }
        }
    }

    override fun onGetTemplate(): Template {
        val builder = ListTemplate.Builder()
            .setTitle("Weather Radar")
            .setHeaderAction(Action.BACK)

        val s = state
        if (loading && s == null) {
            return builder.setLoading(true).build()
        }

        val enabled = s?.settings?.radarEnabled ?: false
        val activeProduct = s?.settings?.radarProduct ?: "n0q"
        val products = s?.radarProducts ?: listOf(
            RadarProductInfo("n0q", "Base Reflectivity", "NEXRAD", false),
            RadarProductInfo("n0b", "Super-Res Reflectivity", "N0B", true),
            RadarProductInfo("n0u", "Base Velocity", "N0U", true),
            RadarProductInfo("n0s", "Storm Relative Velocity", "N0S", true),
            RadarProductInfo("hsr", "Composite Reflectivity (HSR)", "HSR", false),
            RadarProductInfo("eet", "Echo Tops", "EET", false),
            RadarProductInfo("n1p", "1-Hour Precipitation", "N1P", false),
        )

        val limit = listLimit(carContext, fallback = 8)
        val listBuilder = ItemList.Builder()

        listBuilder.addItem(
            Row.Builder()
                .setTitle(if (!enabled) "✓ Radar Off" else "Radar Off")
                .addText("Hide weather radar overlay")
                .setOnClickListener { pick(enabled = false) }
                .build()
        )

        for (p in products.take((limit - 1).coerceAtLeast(1))) {
            val active = enabled && activeProduct == p.id
            val title = if (active) "✓ ${p.name}" else p.name
            val sub = if (p.singleSite) "${p.shortName} · Nearest NEXRAD site" else "${p.shortName} · Regional mosaic"
            listBuilder.addItem(
                Row.Builder()
                    .setTitle(title)
                    .addText(sub)
                    .setOnClickListener { pick(enabled = true, product = p.id) }
                    .build()
            )
        }

        return builder.setSingleList(listBuilder.build()).build()
    }
}
