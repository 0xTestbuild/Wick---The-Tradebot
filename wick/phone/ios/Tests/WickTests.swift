import XCTest

/// Starts the real app on a simulator, with real prices from the internet, and uses it like an owner.
final class WickTests: XCTestCase {
    private func picture(_ name: String) {
        let a = XCTAttachment(screenshot: XCUIScreen.main.screenshot())
        a.name = name
        a.lifetime = .keepAlways
        add(a)
    }

    /// Touches the middle of the element on the screen. XCTest's own `tap` gives up after the app was in the background, because iOS then
    /// has an empty text input window over the page. The touch itself is a real one: if the page did not react, the next step would fail.
    private func touch(_ e: XCUIElement) {
        XCTAssertTrue(e.waitForExistence(timeout: 20))
        e.coordinate(withNormalizedOffset: CGVector(dx: 0.5, dy: 0.5)).tap()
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
        let start = web.buttons["Start with Keycap Cat"]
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
        touch(web.buttons["More"])
        touch(web.staticTexts["Phone"])
        XCTAssertTrue(web.staticTexts.matching(NSPredicate(format: "label BEGINSWITH 'Last look in the background'")).firstMatch.waitForExistence(timeout: 20))
        picture("4 background")
        app.terminate()
        app.launch()
        XCTAssertTrue(web.staticTexts["Trading for you"].waitForExistence(timeout: 90), "it does not go on after a restart")
        touch(web.buttons["Live account"])
        XCTAssertTrue(web.staticTexts["Binance.US"].waitForExistence(timeout: 20))
        picture("5 live account")
    }
}
