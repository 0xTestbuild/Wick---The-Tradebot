"use strict";
// Terms and privacy of the practice edition. make.py puts in the publisher, the date and the contact from edition.json. A new version needs a new number here.
const TERMS = {
  version: "practice 1.0",
  date: "{date}",
  first: "Wick is a trading simulator. All money in it is pretend money. It cannot place a real order.",
  parts: [
    ["1. Agreement", "These Terms of Use are an agreement between you and {publisher} (\"we\", \"us\"). They cover this app and its updates. You accept them when you tick the box and press \"Agree and continue\". If you don't agree, don't use the app."],
    ["2. Who we are", "{publisher}, {place}. {contact}"],
    ["3. Who can use Wick", "You must be at least 18 years old and able to enter a binding contract. You may not use the app where the law forbids it."],
    ["4. A simulator", "The app shows how fixed trading rules would act at market prices, with pretend money. It connects to no broker, bank, wallet or exchange. Pretend money has no value and can't be paid out. Real trades can turn out worse, because real orders fill at other prices and cost other fees."],
    ["5. No financial advice", "The rules are the same for every user. We don't know your finances or goals. Nothing in the app is financial, investment, tax or legal advice, or an offer to buy or sell anything. Words such as BUY NOW and SELL describe what a rule does with pretend money. We are not a broker, an investment adviser or a commodity trading advisor."],
    ["6. Prices", "Prices come from the sources that the app names. They can be late, wrong or missing, and they are not meant for real trading."],
    ["7. The AI check", "The AI check is a small model that learns from past prices on your phone. It can hold back a simulated purchase and can do nothing else. It can be wrong."],
    ["8. Licence", "You may use the app as Apple's standard licence for apps allows. Some parts come from other projects and keep their own licences, which the app lists under Help."],
    ["9. Warranties", "To the fullest extent the law allows, the app is provided \"as is\" and \"as available\", without warranties of any kind. We don't promise that it is free of errors or always available, or that its results say anything about the future."],
    ["10. Liability", "To the fullest extent the law allows, we are not liable for losses from decisions that you make with your own money, or for indirect or consequential damages. Our total liability is limited to US$100. This does not limit liability for fraud, gross negligence, wilful misconduct, or anything else that the law doesn't let us limit."],
    ["11. Law", "The laws of the State of Maryland and US federal law apply. If you are a consumer, you keep the protections of the law where you live and the right to go to your local courts."],
    ["12. Changes", "We may change these terms. The app then shows you the new version and opens no new simulated trades until you accept it."],
    ["13. The rest", "If a part of these terms is not valid, the rest stays in force."],
  ],
};
const PRIVACY = {
  date: "{date}",
  parts: [
    ["Who publishes Wick", "{publisher}, {place}. {contact}"],
    ["What we collect", "Nothing. The app has no account, no advertising and no analytics, and it sends us no data."],
    ["What stays on your phone", "Your practice trades, settings and choices are stored on this phone only and are left out of backups. Deleting the app deletes them."],
    ["Who the app talks to", "To show prices, the app asks CoinLore for coins and the European Central Bank for currencies. Like any internet service, they receive your IP address. The app tells them nothing about you or your practice trades."],
    ["Notifications", "Your phone creates them itself. They don't pass through us."],
    ["If you write to us", "We use your message and your address only to answer you. You can ask us to delete them at any time."],
    ["Children", "Wick is for adults 18 and over."],
    ["Changes", "If this policy changes, the new text comes with an update of the app and carries a new date."],
  ],
};
