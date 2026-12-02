package __APP_PACKAGE__.car

import android.app.NotificationChannel
import android.app.NotificationManager
import android.app.PendingIntent
import android.content.Context
import android.content.Intent
import android.os.Build
import androidx.car.app.notification.CarAppExtender
import androidx.core.app.NotificationCompat
import androidx.core.app.Person
import androidx.core.app.RemoteInput
import org.json.JSONArray
import java.util.concurrent.ConcurrentHashMap

object MessageNotificationHelper {
    const val CHANNEL_ID = "aprs_kiss_messages"
    const val KEY_TEXT_REPLY = "key_aprs_text_reply"
    const val ACTION_REPLY = "__APP_PACKAGE__.ACTION_MESSAGE_REPLY"
    const val ACTION_MARK_READ = "__APP_PACKAGE__.ACTION_MESSAGE_MARK_READ"
    const val EXTRA_CALLSIGN = "extra_callsign"
    const val EXTRA_NOTIF_ID = "extra_notif_id"
    const val EXTRA_OPEN_CONVERSATION = "open_conversation"

    private const val BASE_THREAD_ID = 5000
    private val activeIds = ConcurrentHashMap<String, Int>()

    fun notificationIdFor(call: String): Int {
        val clean = call.trim().uppercase()
        return activeIds.getOrPut(clean) { BASE_THREAD_ID + ((clean.hashCode() and 0x7FFFFFFF) % 4000) }
    }

    private fun smallIconRes(context: Context): Int {
        val id = context.resources.getIdentifier("ic_stat_aprs", "drawable", context.packageName)
        return if (id != 0) id else context.applicationInfo.icon
    }

    private fun ensureChannel(context: Context, channelName: String, silent: Boolean) {
        if (Build.VERSION.SDK_INT < Build.VERSION_CODES.O) return
        val mgr = context.getSystemService(Context.NOTIFICATION_SERVICE) as NotificationManager
        val ch = NotificationChannel(CHANNEL_ID, channelName, NotificationManager.IMPORTANCE_HIGH)
        if (silent) {
            ch.setSound(null, null)
        }
        mgr.createNotificationChannel(ch)
    }

    @JvmStatic
    fun showMessageNotification(
        context: Context,
        call: String,
        myCall: String,
        messagesJson: String,
        unreadTotal: Int,
        channelName: String,
        replyLabel: String,
        markReadLabel: String,
        silent: Boolean,
    ) {
        val senderCall = call.trim().uppercase()
        if (senderCall.isEmpty()) return
        ensureChannel(context, channelName, silent)

        val nid = notificationIdFor(senderCall)
        val mePerson = Person.Builder().setName(myCall.ifBlank { "Me" }).setKey("me").build()
        val remotePerson = Person.Builder().setName(senderCall).setKey(senderCall).build()
        val style = NotificationCompat.MessagingStyle(mePerson)
            .setConversationTitle(senderCall)
            .setGroupConversation(false)

        val arr = try {
            JSONArray(messagesJson)
        } catch (_: Exception) {
            JSONArray()
        }
        for (i in 0 until arr.length()) {
            val m = arr.optJSONObject(i) ?: continue
            val text = m.optString("text")
            if (text.isEmpty()) continue
            val timeMs = m.optLong("time_ms", System.currentTimeMillis())
            val isOut = m.optBoolean("out", false)
            style.addMessage(text, timeMs, if (isOut) null else remotePerson)
        }

        val launchIntent = context.packageManager.getLaunchIntentForPackage(context.packageName)?.apply {
            flags = Intent.FLAG_ACTIVITY_SINGLE_TOP or Intent.FLAG_ACTIVITY_CLEAR_TOP
            putExtra(EXTRA_OPEN_CONVERSATION, senderCall)
        }
        val contentPending = if (launchIntent != null) {
            val flags = PendingIntent.FLAG_UPDATE_CURRENT or
                if (Build.VERSION.SDK_INT >= Build.VERSION_CODES.M) PendingIntent.FLAG_IMMUTABLE else 0
            PendingIntent.getActivity(context, nid, launchIntent, flags)
        } else {
            null
        }

        val remoteInput = RemoteInput.Builder(KEY_TEXT_REPLY)
            .setLabel(replyLabel)
            .build()

        val replyIntent = Intent(context, MessageReplyReceiver::class.java).apply {
            action = ACTION_REPLY
            putExtra(EXTRA_CALLSIGN, senderCall)
            putExtra(EXTRA_NOTIF_ID, nid)
        }
        val replyFlags = PendingIntent.FLAG_UPDATE_CURRENT or
            if (Build.VERSION.SDK_INT >= Build.VERSION_CODES.S) PendingIntent.FLAG_MUTABLE else 0
        val replyPending = PendingIntent.getBroadcast(context, nid * 2, replyIntent, replyFlags)

        val replyAction = NotificationCompat.Action.Builder(smallIconRes(context), replyLabel, replyPending)
            .addRemoteInput(remoteInput)
            .setSemanticAction(NotificationCompat.Action.SEMANTIC_ACTION_REPLY)
            .setShowsUserInterface(false)
            .setAllowGeneratedReplies(true)
            .build()

        val readIntent = Intent(context, MessageReplyReceiver::class.java).apply {
            action = ACTION_MARK_READ
            putExtra(EXTRA_CALLSIGN, senderCall)
            putExtra(EXTRA_NOTIF_ID, nid)
        }
        val readFlags = PendingIntent.FLAG_UPDATE_CURRENT or
            if (Build.VERSION.SDK_INT >= Build.VERSION_CODES.M) PendingIntent.FLAG_IMMUTABLE else 0
        val readPending = PendingIntent.getBroadcast(context, nid * 2 + 1, readIntent, readFlags)

        val readAction = NotificationCompat.Action.Builder(smallIconRes(context), markReadLabel, readPending)
            .setSemanticAction(NotificationCompat.Action.SEMANTIC_ACTION_MARK_AS_READ)
            .setShowsUserInterface(false)
            .build()

        val builder = NotificationCompat.Builder(context, CHANNEL_ID)
            .setSmallIcon(smallIconRes(context))
            .setStyle(style)
            .setCategory(NotificationCompat.CATEGORY_MESSAGE)
            .setPriority(NotificationCompat.PRIORITY_HIGH)
            .setAutoCancel(true)
            .setNumber(unreadTotal.coerceAtLeast(1))
            .addAction(replyAction)
            .addAction(readAction)
            .extend(CarAppExtender.Builder().build())

        if (contentPending != null) {
            builder.setContentIntent(contentPending)
        }

        val mgr = context.getSystemService(Context.NOTIFICATION_SERVICE) as NotificationManager
        mgr.notify(nid, builder.build())
    }

    @JvmStatic
    fun cancelThread(context: Context, call: String) {
        val clean = call.trim().uppercase()
        if (clean.isEmpty()) return
        val nid = activeIds.remove(clean) ?: notificationIdFor(clean)
        val mgr = context.getSystemService(Context.NOTIFICATION_SERVICE) as NotificationManager
        mgr.cancel(nid)
    }

    @JvmStatic
    fun cancelAllThreads(context: Context) {
        val mgr = context.getSystemService(Context.NOTIFICATION_SERVICE) as NotificationManager
        for (nid in activeIds.values) {
            mgr.cancel(nid)
        }
        activeIds.clear()
    }
}
