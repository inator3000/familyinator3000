# Close family and notifications

**Close family** is your personal list of the people in an archive you are
closest to. Other members cannot see it. Familyinator notifies you of these
people's birthdays and anniversaries in the app, by Web Push or by ntfy.

## Create your list

- On a person's page, select the heart icon (**Add to close family**).
  Select it again (**In close family**) to remove the person from the list.
- On the **People** page, while your list is empty, select **Suggest from
  Home person**. This suggests parents, partners, children, siblings,
  grandparents and grandchildren, all ticked. Nothing is added until you
  select **Add**. Once your list contains people, the same action is in the
  page's action menu.

On the People page, people on your list have a small heart icon, and the
**Close family** filter shows only them. Each archive has its own list.

::: details What the list is not
The list is not part of the archive data: it is not exported. When two
people are merged, the list entry moves to the person who is kept, and
undoing an import removes the imported people from the list.
:::

## Where their dates appear

| Where | What |
| --- | --- |
| **Dashboard and Timeline** | In Upcoming, **Whose dates: Your close family** shows only their dates. A wedding anniversary is included if either partner is on the list |
| **The bell** | Each date on the day, in the app |
| **Web Push or ntfy** | One daily summary per archive, and optionally each date as a separate notification |

## Notification settings

**Settings → Notifications**:

<ExampleSwitch />

<Shot name="desktop-notifications" alt="Settings → Notifications" />

| Setting | Description |
| --- | --- |
| **This device** | Enables Web Push in the current browser. The browser asks for permission first |
| **Close family** | Lists every archive you belong to, with the number of people on your list there and an **Open on People** link. If your list in an archive is empty, it shows "Nobody yet — nothing is sent from it" |
| **Remind ahead** | Off, 1, 3 or 7 days: also send a reminder that many days before each date, in every archive |
| **Channels** | Where each type of notification is sent. **Birthdays**, **Wedding anniversaries** and **Death anniversaries** appear in the app (the bell) by default; the **Daily digest** is sent as a push notification. You can tick ntfy or Web Push for any of them |
| **Time of the day's notices** | 09:00 by default, in the time zone set in **Preferences**, or your browser's; an account with neither uses UTC |
| **Quiet hours** | No push notifications are sent during this period |

Once a day, at the time you set, each archive sends you its dates for that
day (and any Remind ahead reminders). The digest has the title "Close family
· Roosevelt family" and the text "Today: … · In 3 days: …". Each notification
opens the person, or the wedding, in the archive it belongs to.

The archive's [Upcoming settings](./timeline#upcoming-settings) also apply:
no notifications are sent for a date type that is turned off there.

If the app was not running at the notification time, the missed
notifications are not sent the next day.

## Web Push on a phone

On Android, enable notifications in the browser. On an iPhone or iPad, first
add the app to the Home Screen (Share → Add to Home Screen), open it from
there, and then enable notifications.

## ntfy

1. In **Settings → Notifications**, save your topic URL, such as
   `https://ntfy.sh/my-family-xyz`, and, for a protected topic, its access
   token.
2. Select **Send test**.
3. Tick ntfy for the notifications you want to receive there.

The token is stored encrypted and is never shown again; the page only shows
that a token is set.

::: info A self-hosted ntfy server
By default, notifications can only be sent to public addresses. To use an
ntfy server on your own network, add its network to `NTFY_ALLOWED_NETWORKS`
on the server ([Configuration](../reference/configuration#notifications)).
:::
