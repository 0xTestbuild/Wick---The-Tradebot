import BackgroundTasks
import UIKit
import UserNotifications

/// Runs the trading program and does what only the phone can do for it.
final class Engine: NSObject, UNUserNotificationCenterDelegate, @unchecked Sendable {
    static let shared = Engine()
    static let name = Bundle.main.object(forInfoDictionaryKey: "CFBundleDisplayName") as? String ?? "Wick"
    static let look = Bundle.main.bundleIdentifier! + ".look", long = Bundle.main.bundleIdentifier! + ".long"
    private let ready = NSCondition()
    private var started: Bool?
    private(set) var problem = ""

    /// Python needs more stack than the system's own work queues give.
    private func thread(_ work: @escaping @Sendable () -> Void) {
        let t = Thread(block: work)
        t.stackSize = 8 << 20
        t.qualityOfService = .userInitiated
        t.start()
    }

    func start() {
        UNUserNotificationCenter.current().delegate = self
        thread { [self] in
            let folder = FileManager.default.urls(for: .applicationSupportDirectory, in: .userDomainMask)[0].appendingPathComponent("wick")
            var good = false
            do {
                try FileManager.default.createDirectory(at: folder, withIntermediateDirectories: true)
                // Records stay on this phone, and the program can read them while the phone is locked
                var u = folder, v = URLResourceValues()
                v.isExcludedFromBackup = true
                try u.setResourceValues(v)
                try FileManager.default.setAttributes([.protectionKey: FileProtectionType.completeUntilFirstUserAuthentication], ofItemAtPath: folder.path)
                try WickPython.start(in: folder.path) { [self] what, arg in host(what, arg) }
                good = true
            } catch {
                problem = error.localizedDescription
                NSLog("Wick: %@", problem)
            }
            ready.lock()
            started = good
            ready.broadcast()
            ready.unlock()
        }
    }

    /// Calls the program and comes back on the main thread. Waits until the program has started.
    func call(_ what: String, _ arg: String = "", then: @escaping @MainActor (Data?) -> Void = { _ in }) {
        thread { [self] in
            ready.lock()
            while started == nil { ready.wait() }
            let good = started == true
            ready.unlock()
            let out = good ? WickPython.call(what, arg: arg) : nil
            DispatchQueue.main.async { then(out) }
        }
    }

    // MARK: - what the program asks for

    private func host(_ what: String, _ arg: String) -> String {
        let m = (try? JSONSerialization.jsonObject(with: Data(arg.utf8)) as? [String: Any]) ?? [:]
        let name = m["name"] as? String ?? ""
        switch what {
        case "key_get":
            switch KeyBox.get(name) {
            case .success(let v): return v.map { json(["value": $0]) } ?? "{}"
            case .failure: return "{\"error\": \"failed\"}"
            }
        case "key_set": return KeyBox.set(name, m["value"] as? String ?? "") ? "{}" : "{\"error\": \"failed\"}"
        case "key_forget": return KeyBox.forget(name) ? "{}" : "{\"error\": \"failed\"}"
        case "notify":
            let n = UNMutableNotificationContent()
            n.title = m["title"] as? String ?? Engine.name
            n.body = m["text"] as? String ?? ""
            n.sound = .default
            UNUserNotificationCenter.current().add(UNNotificationRequest(identifier: UUID().uuidString, content: n, trigger: nil))
        case "begin": UNUserNotificationCenter.current().requestAuthorization(options: [.alert, .sound]) { _, _ in }
        case "stay_on":
            let on = m["on"] as? Bool ?? false
            DispatchQueue.main.async { UIApplication.shared.isIdleTimerDisabled = on }
        default: return "{\"error\": \"unknown\"}"
        }
        return "{}"
    }

    private func json(_ m: [String: String]) -> String {
        String(decoding: (try? JSONSerialization.data(withJSONObject: m)) ?? Data("{}".utf8), as: UTF8.self)
    }

    func userNotificationCenter(_ c: UNUserNotificationCenter, willPresent n: UNNotification) async -> UNNotificationPresentationOptions { [.banner, .list] }

    // MARK: - the background. iOS decides when these run

    func register() {
        for id in [Engine.look, Engine.long] {
            BGTaskScheduler.shared.register(forTaskWithIdentifier: id, using: .main) { [self] task in
                plan()
                var over = false
                task.expirationHandler = { DispatchQueue.main.async { if !over { over = true; task.setTaskCompleted(success: false) } } }
                call("look", id == Engine.look ? "20" : "60") { _ in if !over { over = true; task.setTaskCompleted(success: true) } }
            }
        }
    }

    func plan() {
        let short = BGAppRefreshTaskRequest(identifier: Engine.look)
        short.earliestBeginDate = Date(timeIntervalSinceNow: 10 * 60)
        let long = BGProcessingTaskRequest(identifier: Engine.long)
        long.earliestBeginDate = Date(timeIntervalSinceNow: 30 * 60)
        long.requiresNetworkConnectivity = true
        for r in [short, long] {
            do { try BGTaskScheduler.shared.submit(r) } catch { NSLog("Wick: no background task: %@", "\(error)") }
        }
    }

    /// The page is closed: finish orders and stops in the time that iOS still gives, then rest.
    @MainActor func leave() {
        var id = UIBackgroundTaskIdentifier.invalid
        let end = { if id != .invalid { UIApplication.shared.endBackgroundTask(id); id = .invalid } }
        id = UIApplication.shared.beginBackgroundTask { end() }
        call("back", "20") { [self] data in
            let m = data.flatMap { try? JSONSerialization.jsonObject(with: $0) as? [String: Any] } ?? [:]
            if m["needed"] as? Bool == true { plan() } else { BGTaskScheduler.shared.cancelAllTaskRequests() }
            end()
        }
    }
}
