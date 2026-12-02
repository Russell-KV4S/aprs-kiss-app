package __APP_PACKAGE__.car

import androidx.car.app.CarContext
import androidx.car.app.CarToast
import androidx.car.app.Screen
import androidx.car.app.model.Action
import androidx.car.app.model.ItemList
import androidx.car.app.model.Row
import androidx.car.app.model.SearchTemplate
import androidx.car.app.model.Template

class CarComposeScreen(
    carContext: CarContext,
    private val call: String,
    private val quickMessages: List<String>,
) : Screen(carContext) {

    @Volatile
    private var draft: String = ""

    private fun sendText(text: String) {
        val cleaned = text.trim()
        if (cleaned.isEmpty()) return
        CarBridge.executor.execute {
            val (ok, err) = CarBridge.sendMessage(carContext, call, cleaned)
            CarBridge.runOnMain {
                if (ok) {
                    CarToast.makeText(carContext, "Sent to $call", CarToast.LENGTH_SHORT).show()
                    screenManager.pop()
                } else {
                    CarToast.makeText(carContext, err, CarToast.LENGTH_LONG).show()
                }
            }
        }
    }

    override fun onGetTemplate(): Template {
        val limit = listLimit(carContext)
        val listBuilder = ItemList.Builder()
            .setNoItemsMessage("Speak or type a message for $call")

        if (draft.isNotBlank()) {
            val preview = draft.trim()
            listBuilder.addItem(
                Row.Builder()
                    .setTitle("Send to $call")
                    .addText(preview)
                    .setOnClickListener { sendText(preview) }
                    .build()
            )
        }

        val remaining = (limit - if (draft.isNotBlank()) 1 else 0).coerceAtLeast(0)
        for (q in quickMessages.take(remaining)) {
            listBuilder.addItem(
                Row.Builder()
                    .setTitle(q)
                    .setOnClickListener { sendText(q) }
                    .build()
            )
        }

        return SearchTemplate.Builder(
            object : SearchTemplate.SearchCallback {
                override fun onSearchTextChanged(searchText: String) {
                    draft = searchText
                    invalidate()
                }

                override fun onSearchSubmitted(searchText: String) {
                    sendText(searchText)
                }
            }
        )
            .setHeaderAction(Action.BACK)
            .setSearchHint("Message $call…")
            .setInitialSearchText(draft)
            .setShowKeyboardByDefault(true)
            .setItemList(listBuilder.build())
            .build()
    }
}
