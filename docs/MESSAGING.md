# Messages – a short guide

Write to other APRS stations by radio, over the internet, or both. The app repeats a message until the other station
acknowledges it, and shows you how it is doing.

## Send a message

1. Open **Messages** and tap **+**, or open a conversation you already have.
2. Choose how it goes with the two icons by the message field: the handheld is radio, the globe is the internet. You can
   have both on.
3. Write the message and tap **Send**.

A long text is split into several messages, at most five. If it is still too long, the field turns red and says how many
characters to remove; you can send it once it fits.

Other buttons under the field add your position or one of your ready texts
(templates).

Messages you send are on the right, messages you receive on the left.

<picture><source media="(prefers-color-scheme: light)" srcset="../assets/messaging-list-light.png"><img src="../assets/messaging-list.png" alt="The list of conversations: two with unread messages, one with a message not acknowledged, and a group" width="360"></picture>

In the list, a red number counts unread messages and a red **!** means one of yours was not acknowledged.

## What the marks and colours mean

| Mark | Meaning |
|---|---|
| 🕓 | not sent yet |
| ✓ | sent |
| 📡 | a digipeater repeated it, so it is on its way |
| ✓✓ | the other station has it |
| ⛔ | the other station refused it |
| ❗ | not acknowledged |

| Colour of your message | Meaning |
|---|---|
| amber | still waiting |
| red | not acknowledged, or refused |
| grey, with a crossed paper plane | cancelled |
| the usual colour | delivered, or needs no acknowledgement |

<picture><source media="(prefers-color-scheme: light)" srcset="../assets/messaging-colours-light.png"><img src="../assets/messaging-colours.png" alt="Three sent messages: a green one delivered, a grey one cancelled and a red one not acknowledged" width="360"></picture>

## While a message waits

<picture><source media="(prefers-color-scheme: light)" srcset="../assets/messaging-waiting-light.png"><img src="../assets/messaging-waiting.png" alt="A conversation: received messages on the left, sent ones on the right; one waits for its next try, the next waits for it" width="360"></picture>

Under the message you see how many times it was tried and when it goes next, for example *Try 2 of 5 · next in 0:45*.

| You want to | Do this |
|---|---|
| stop one message | *Cancel sending* |
| stop all messages to this station | *Cancel pending* above the conversation |
| send it now and begin the tries again | *Start over* |
| send it another way | tap *Radio* or *Internet* on the message and choose |

With the usual settings a message is tried 5 times in 7½ minutes. If there is still no answer 4 minutes later, it is
marked *Not acknowledged*.

**Blocked** means the message cannot go out right now, and says why: for example, transmitting is off or the radio is not
connected. The tries stop counting and go on by themselves once the problem is gone.

**One at a time.** Each station gets your messages in the order you wrote them. The next one says *Waits for the message
before it* and goes once the first is acknowledged, cancelled or given up. Messages to other stations do not wait.

## When there is no answer

- *Re-TX* on the message sends it again. A station that already has it does not show it twice.
- *Edit*, in the **⋯** menu, puts the text back in the message field, so you can change it and send it.

**Retry when the station is heard** sends the message again by itself when the other station comes back on the air. It is
good for stations that are often out of range or switched off. Turn it on in **Settings › Messaging**.

- It covers every message without an acknowledgement, also those from before you closed the app. Cancelled and refused
  messages are not sent again.
- It gives up 2 hours after the last regular try. You can change the time.
- The station must be heard the same way the message goes: by radio, or over the internet.

## If you close the app

Messages are not repeated while the app is closed. When you open it again, those still waiting are marked *Not
acknowledged*, or wait for the station if *Retry when the station is heard* is on.

## Groups

A message to a group, such as ALL or QST, is for everyone who reads that group. Add the groups you want to read in
**Settings › Messaging › Message groups**. Each has its own conversation, and what you write there goes to the whole group.

Group messages go once and are never acknowledged.

## Services

**Services** has stations that answer automatically: weather, repeaters, satellite passes, e-mail, Winlink and more. Pick a
command and the app writes the message for you.

## Block a station

Choose *Block* in the **⋮** menu of its conversation. You no longer see its messages or hear about them, but it stays on the
map. An emergency is always shown. To undo it, use the same menu or **Settings › Messaging › Blocked callsigns**.

## Settings

All of these are in **Settings › Messaging**.

<picture><source media="(prefers-color-scheme: light)" srcset="../assets/messaging-settings-light.png"><img src="../assets/messaging-settings.png" alt="Settings, Messaging: the retries, Retry when the station is heard and the time limit" width="360"></picture>

| Setting | What it does | At first |
|---|---|---|
| Message retries | the waits between tries, in seconds | 30, 60, 120, 240 |
| Retry when the station is heard | sends unanswered messages again when the station is back | off |
| Give up after | how long to wait for the station, in minutes; 0 is no limit | 120 |
| Number messages and wait for an acknowledgement | off: each message goes once and you do not learn if it arrived | on |
| Send messages without accents | for radios that garble accented letters | off |
| Answer APRS queries | the app answers when another station asks for your position, status and so on | on |
| Message groups | the groups you read | none |
| Message templates | your ready texts | – |

Sounds and notifications are in **Settings › Notifications**.

To fill in messages that came while the app was off, add your free aprs.fi key in **Settings › Message history**.

## If messages do not get through

| What you see | What to check |
|---|---|
| Blocked | the reason next to it: turn transmitting on, or connect the radio or the internet |
| ✓ but never ✓✓ | the station may be out of range or off, or may not acknowledge messages |
| *Waits for the message before it* for a long time | *Cancel sending* on the first message lets the next one go |
| Garbled letters at the other end | turn on *Send messages without accents* |
| Nothing arrives over the internet | APRS-IS must be on and connected |
