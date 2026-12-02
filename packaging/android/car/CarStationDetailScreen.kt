package __APP_PACKAGE__.car

import android.content.Intent
import android.net.Uri
import androidx.car.app.CarContext
import androidx.car.app.CarToast
import androidx.car.app.Screen
import androidx.car.app.model.Action
import androidx.car.app.model.ActionStrip
import androidx.car.app.model.Pane
import androidx.car.app.model.PaneTemplate
import androidx.car.app.model.Row
import androidx.car.app.model.Template
import kotlin.math.roundToInt

class CarStationDetailScreen(
    carContext: CarContext,
    private val station: CarStation,
    private val unitsMiles: Boolean,
    private val renderer: AprsMapSurfaceRenderer,
) : Screen(carContext) {

    private fun navigateToStation() {
        val lat = station.lat
        val lon = station.lon
        if (lat == null || lon == null) {
            CarToast.makeText(carContext, "No position for ${station.call}", CarToast.LENGTH_SHORT).show()
            return
        }
        val uri = Uri.parse("geo:$lat,$lon?q=$lat,$lon(${Uri.encode(station.call)})")
        val intent = Intent(CarContext.ACTION_NAVIGATE, uri)
        try {
            carContext.startCarApp(intent)
        } catch (_: Exception) {
            CarToast.makeText(carContext, "No navigation app available", CarToast.LENGTH_SHORT).show()
        }
    }

    override fun onGetTemplate(): Template {
        val pane = Pane.Builder()

        val dist = CarBridge.formatDistance(station.distanceKm, unitsMiles)
        val where = buildString {
            if (dist.isNotEmpty()) append(dist)
            if (station.bearing != null) append(" ${station.bearing}")
            if (isNotEmpty()) append(" · ")
            append(CarBridge.formatAge(station.ageSec))
            append(" ago · ")
            append(if (station.via == "rf") "Radio (RF)" else "APRS-IS")
        }
        pane.addRow(
            Row.Builder()
                .setTitle("Position & Signal")
                .addText(where)
                .build()
        )

        if (station.comment.isNotBlank()) {
            pane.addRow(
                Row.Builder()
                    .setTitle("Comment")
                    .addText(station.comment)
                    .build()
            )
        } else if (station.tempC != null || station.speedKmh != null) {
            val extra = mutableListOf<String>()
            station.tempC?.let { c ->
                val t = if (unitsMiles) "${((c * 9 / 5) + 32).roundToInt()}°F" else "${c.roundToInt()}°C"
                extra.add(t)
            }
            station.speedKmh?.let { k ->
                val spd = if (unitsMiles) "${(k / 1.609344).roundToInt()} mph" else "${k.roundToInt()} km/h"
                extra.add(spd)
            }
            pane.addRow(
                Row.Builder()
                    .setTitle("Telemetry")
                    .addText(extra.joinToString(" · "))
                    .build()
            )
        }

        if (station.lat != null && station.lon != null) {
            pane.addAction(
                Action.Builder()
                    .setTitle("Navigate")
                    .apply {
                        if (carContext.carAppApiLevel >= 2) setFlags(Action.FLAG_PRIMARY)
                        carIcon(carContext, "ic_car_navigate")?.let { setIcon(it) }
                    }
                    .setOnClickListener { navigateToStation() }
                    .build()
            )
        }

        pane.addAction(
            Action.Builder()
                .setTitle("Message")
                .apply { carIcon(carContext, "ic_car_messages")?.let { setIcon(it) } }
                .setOnClickListener {
                    screenManager.push(CarChatScreen(carContext, station.call))
                }
                .build()
        )

        val builder = PaneTemplate.Builder(pane.build())
            .setTitle(station.call)
            .setHeaderAction(Action.BACK)

        if (station.lat != null && station.lon != null) {
            builder.setActionStrip(
                ActionStrip.Builder()
                    .addAction(
                        Action.Builder()
                            .setTitle("Show on Map")
                            .setOnClickListener {
                                renderer.focusStation(station.lat, station.lon)
                                screenManager.popToRoot()
                            }
                            .build()
                    )
                    .build()
            )
        }

        return builder.build()
    }
}
