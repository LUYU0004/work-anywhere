import SwiftUI

@main
struct Working996App: App {
    @StateObject private var model = WebAppModel()

    var body: some Scene {
        WindowGroup {
            ContentView(model: model)
        }
    }
}
