import XCTest

/// Starts the real app on a simulator, with real prices from the internet, and uses it like an owner.
final class WickTests: XCTestCase {
    private func picture(_ name: String) {
        let a = XCTAttachment(screenshot: XCUIScreen.main.screenshot())
        a.name = name
        a.lifetime = .keepAlways
        add(a)
    }

    /// The first button or text that starts like this. Text inside a button belongs to the button's label.
    private func thing(_ app: XCUIApplication, _ start: String, _ kind: XCUIElement.ElementType = .any) -> XCUIElement {
        app.webViews.descendants(matching: kind).matching(NSPredicate(format: "label BEGINSWITH %@", start)).firstMatch
    }

    /// Touches the middle of a button. After the app was in the background XCTest's own `tap` finds no point to touch, and a coordinate
    /// taken from the element lands on its corner. So the point is counted from the corner of the screen.
    private func touch(_ app: XCUIApplication, _ start: String) {
        let e = thing(app, start, .button)
        XCTAssertTrue(e.waitForExistence(timeout: 30), "no button \(start)")
        var f = e.frame
        for _ in 0..<10 where f.isInfinite || f.isNull || f.isEmpty { usleep(300_000); f = e.frame }      // the page drew itself anew just now
        app.coordinate(withNormalizedOffset: .zero).withOffset(CGVector(dx: f.midX, dy: f.midY)).tap()
    }

    func testFirstStartPricesAndBackground() {
        continueAfterFailure = false
        let app = XCUIApplication(), web = app.webViews
        app.launch()
        // The terms come first. A web page's check box is a switch here, and its words are a text beside it
        let agree = web.buttons["Agree and continue"], box = web.switches.firstMatch
        XCTAssertTrue(agree.waitForExistence(timeout: 90))
        picture("0 terms")
        (box.exists ? box : web.staticTexts["I am 18 or older, I have read the Terms of Use, and I accept them."].firstMatch).tap()
        agree.tap()
        let start = web.buttons["Start with Tux Terminal"]
        XCTAssertTrue(start.waitForExistence(timeout: 30))
        picture("1 first start")
        start.tap()
        let board = XCUIApplication(bundleIdentifier: "com.apple.springboard")
        if board.buttons["Allow"].waitForExistence(timeout: 10) { board.buttons["Allow"].tap() }
        XCTAssertTrue(web.staticTexts["Trading for you"].waitForExistence(timeout: 60))
        XCTAssertTrue(web.staticTexts["$1,000.00"].firstMatch.waitForExistence(timeout: 60))
        picture("2 home")
        web.buttons["Market"].tap()
        XCTAssertTrue(web.staticTexts["Bitcoin"].waitForExistence(timeout: 20))
        XCTAssertTrue(web.staticTexts.matching(NSPredicate(format: "label BEGINSWITH 'Up ' OR label BEGINSWITH 'Down '")).firstMatch.waitForExistence(timeout: 90), "no live price")
        picture("3 market")
        XCUIDevice.shared.press(.home)
        sleep(25)
        app.activate()
        touch(app, "More")
        touch(app, "Phone")
        XCTAssertTrue(thing(app, "Last look in the background").waitForExistence(timeout: 20), "no look in the background")
        picture("4 background")
        app.terminate()
        app.launch()
        XCTAssertTrue(web.staticTexts["Trading for you"].waitForExistence(timeout: 90), "it does not go on after a restart")
        if ProcessInfo.processInfo.environment["WICK_PRACTICE"] == "1" {        // the edition for the App Store
            XCTAssertFalse(thing(app, "Live account").exists, "the practice edition offers a live account")
            XCTAssertFalse(thing(app, "Accounts").exists, "the practice edition offers to connect an account")
            touch(app, "More")
            touch(app, "Help")
            XCTAssertTrue(thing(app, "Is any of this money real?").waitForExistence(timeout: 20), "no help page")
            picture("5 help")
            return
        }
        touch(app, "Live account")
        XCTAssertTrue(thing(app, "Binance.US").waitForExistence(timeout: 20), "no choice of platforms")
        picture("5 live account")
    }
}
