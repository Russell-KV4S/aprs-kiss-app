package __APP_PACKAGE__.car

import android.app.NotificationManager
import android.content.BroadcastReceiver
import android.content.Context
import android.content.Intent
import androidx.core.app.RemoteInput

class MessageReplyReceiver : BroadcastReceiver() {
    override fun onReceive(context: Context, intent: Intent) {
        val call = intent.getStringExtra(MessageNotificationHelper.EXTRA_CALLSIGN)?.trim()?.uppercase() ?: return
        val nid = intent.getIntExtra(MessageNotificationHelper.EXTRA_NOTIF_ID, 0)
        val pending = goAsync()

        CarBridge.executor.execute {
            try {
                when (intent.action) {
                    MessageNotificationHelper.ACTION_REPLY -> {
                        val results = RemoteInput.getResultsFromIntent(intent)
                        val replyText = results?.getCharSequence(MessageNotificationHelper.KEY_TEXT_REPLY)?.toString()?.trim()
                        if (!replyText.isNullOrEmpty()) {
                            val (ok, _) = CarBridge.sendMessage(context, call, replyText)
                            if (ok) {
                                CarBridge.markRead(context, call)
                                cancelNotification(context, call, nid)
                            }
                        }
                    }
                    MessageNotificationHelper.ACTION_MARK_READ -> {
                        CarBridge.markRead(context, call)
                        cancelNotification(context, call, nid)
                    }
                }
            } finally {
                pending.finish()
            }
        }
    }

    private fun cancelNotification(context: Context, call: String, nid: Int) {
        MessageNotificationHelper.cancelThread(context, call)
        if (nid != 0) {
            val mgr = context.getSystemService(Context.NOTIFICATION_SERVICE) as NotificationManager
            mgr.cancel(nid)
        }
    }
}
