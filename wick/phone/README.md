# Wick for Android and iPhone

The same bots, limits, platforms and records as the [companion](../README.md), inside the phone. No computer, no robot and no server is needed, and nobody else gets the owner's keys.

- **First start**: choose a bot. It trades by itself at once, with $1,000 of pretend money at real prices.
- **Real money** is the owner's own step under Live account: connect an account at OANDA, Binance.US or Binance.com, make one small real trade, set limits, switch it on. See [LIVE_USE.md](../docs/LIVE_USE.md). UNVERIFIED with a real account, like the companion.
- **Keys** are kept by the Android Keystore or the iPhone's Keychain, on this phone only. Neither keys nor records go into a backup.
- **One device for each account.** Do not let a phone and a computer trade in the same account.

## While the app is closed

A phone puts apps to sleep, so Wick trades in short looks: it fetches prices, applies rules and stops, waits for its orders, and rests.

| | Android | iPhone |
| --- | --- | --- |
| How often | about every 10 minutes, every minute while charging | iOS decides: often several times a day, sometimes not for hours |
| Goes on after a restart of the phone | yes | after iOS wakes it or the owner opens it |
| Ends it | "Force stop", or a battery saver of the maker | swiping the app away in the app switcher |

Stops at a connected platform rest there and work with the phone off. Stops of Wick's own practice account are checked only in a look. The bots' rules use finished bars of an hour or a day. Keycap Cat and Vault Drake need four hour bars and wait until such prices are back. For trading without a break on an iPhone, leave Wick open on the charger and switch on "Keep the screen on" under More, Phone.

## How it is built

`wick_companion/phone.py` runs the companion's program and has one door, `call`. The apps around it are small: Java in `android/`, Swift and Objective-C in `ios/`. They show the page of the companion, keep the keys, send notifications and wake the program. There is no web server and no open port. The page can load nothing from the internet.

**Android** needs JDK 17 or newer, the Android SDK and Python 3.13:

```bash
cd wick/phone/android
gradle assembleDebug                       # Gradle 8.14, or open the folder in Android Studio
adb install app/build/outputs/apk/debug/app-debug.apk
python try_app.py pictures                 # uses the installed app like an owner
```

For a signed release set `WICK_KEYSTORE` and `WICK_KEYSTORE_PASSWORD` and run `gradle assembleRelease`.

**iPhone** needs a Mac with Xcode 16 or newer:

```bash
cd wick/phone/ios
bash prepare.sh                            # fetches Python and numpy for iOS, with fixed checksums
echo "DEVELOPMENT_TEAM = YOUR_TEAM_ID" > Signing.xcconfig
open Wick.xcodeproj                        # choose the iPhone and press Run
```

With a free Apple account the app runs for 7 days, then press Run again. With the paid developer program it lasts, and TestFlight can bring it to other iPhones.

The workflow `wick-phone.yml` builds both apps and uses them on a virtual Android phone and a virtual iPhone, with real prices and pretend money.

## The app stores

Not submitted. Both stores have special rules for apps that trade:

- Apple says that trading apps [should be submitted by the financial institution](https://developer.apple.com/app-store/review/guidelines/) that performs the service, with the licences needed in each country (3.2.1 viii, 5.1.1 ix).
- Apple does not allow [unlocking features with a code](https://developer.apple.com/app-store/review/guidelines/) (3.1.1), with exceptions for apps that belong to a device. So Wick Plus would need an in-app purchase or Apple's yes before the iPhone app goes into the store. The app shows no way to buy it.
- Google asks for an [organization account](https://support.google.com/googleplay/android-developer/answer/13634885) for apps with financial services, and a declaration of the financial features.
