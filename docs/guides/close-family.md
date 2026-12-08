# Close family and notifications

**Close family** is your own list of the people who matter most to you in an
archive. Nobody else sees it. Familyinator tells you their birthdays and
anniversaries: in the app, by Web Push, or by ntfy.

## Make your list

- On a person's page, the heart: **Add to close family**, and again to take
  them out (**In close family**).
- On **People**, with your list empty: **Suggest from Home person** offers
  parents, partners, children, siblings, grandparents and grandchildren, all
  ticked. Nothing is added until you press **Add**. With people in the list,
  the same suggestion is one of the page's actions.

People shows a small heart on their rows, and the **Close family** filter
shows only them. Each archive has its own list.

::: details What the list is not
It is not archive data: it is not exported, it moves to the person who stays
when two are merged, and undoing an import takes its people off the list.
:::

## Where their dates show

| Where | What |
| --- | --- |
| **Dashboard and Timeline** | Upcoming's **Whose dates: Your close family** shows only theirs. A wedding counts when either partner is on the list |
| **The bell** | Each date on its day, in the app |
| **Web Push or ntfy** | One daily digest per archive, and each date too if you tick it |

## Notification settings

**Settings → Notifications**:

![Settings → Notifications](/screenshots/desktop-notifications.webp){.shot}

| Setting | What it does |
| --- | --- |
| **This device** | Turns Web Push on for the browser you are in. The browser asks first |
| **Close family** | Every archive you are in, with the size of your list there and **Open on People**. An archive where your list is empty says "Nobody yet — nothing is sent from it" |
| **Remind ahead** | Off, 1, 3 or 7 days: also tell each date that many days before it, in every archive |
| **Channels** | Where each kind goes. **Birthdays**, **Wedding anniversaries** and **Death anniversaries** are in the app (the bell) by default; the **Daily digest** is pushed. Tick ntfy, or Web Push, for any of them |
| **Time of the day's notices** | 09:00 unless you change it, in your time zone from **Preferences** |
| **Quiet hours** | No pushes in that window |

Once a day, at that time, each archive tells you its dates for the day (and
Remind ahead's). The digest is titled "Close family · Roosevelt family" and reads
"Today: … · In 3 days: …". Each notice opens its person, or the wedding, in its
own archive.

The archive's [Upcoming settings](./timeline#upcoming-settings) apply: a kind
switched off there is not told.

A day the app was down past its time is not caught up the next day.

## Web Push on a phone

On Android, turn it on in the browser. On an iPhone or iPad, add the app to
the Home Screen first (Share → Add to Home Screen), open it from there, then
turn it on.

## ntfy

1. In **Settings → Notifications**, save your topic URL, such as
   `https://ntfy.sh/my-family-xyz`, and for a protected topic its access
   token.
2. Press **Send test**.
3. Tick ntfy for the notices you want there.

The token is stored encrypted and never shown again; the page only says that
one is set.

::: info A self-hosted ntfy
Topics reach public addresses only. An ntfy on your own network needs its
network in `NTFY_ALLOWED_NETWORKS` on the server
([Configuration](../reference/configuration#notifications)).
:::
