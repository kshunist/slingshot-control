import SwiftUI

/// The tabs of the settings window.
enum SettingsTab: String, Hashable {
    case general, appearance, setup
}

/// Menu bar › Settings… (2026-12-06): one window, three tabs - how the
/// slingshot feels (General), how it looks (Appearance), and what it needs
/// to work (Setup, the setup check that was its own window). Settings take
/// effect from the next pull.
struct SettingsView: View {
    @Bindable var model: SetupModel
    @Bindable var set = AppSettings.shared

    var body: some View {
        TabView(selection: $model.tab) {
            general
                .tabItem { Label("General", systemImage: "hand.draw") }
                .tag(SettingsTab.general)
            appearance
                .tabItem { Label("Appearance", systemImage: "paintpalette") }
                .tag(SettingsTab.appearance)
            SetupView(model: model)
                .tabItem {
                    Label(model.needsAttention ? "Setup ⚠︎" : "Setup",
                          systemImage: model.needsAttention ? "exclamationmark.triangle" : "checkmark.circle")
                }
                .tag(SettingsTab.setup)
        }
        .frame(width: 680)
        .fixedSize(horizontal: false, vertical: true)
    }

    private var general: some View {
        Form {
            Section("Gesture") {
                LabeledContent {
                    slider($set.sensitivity, 0.7...1.6, step: 0.05,
                           low: "Less", high: "More", value: String(format: "%.2f×", set.sensitivity))
                } label: {
                    Text("Sensitivity")
                    Text("Higher: a shorter pull reaches as far")
                }
                Picker("Open windows by", selection: $model.openStyle) {
                    ForEach(OpenStyle.allCases) { Text($0.title).tag($0) }
                }
                Toggle(isOn: $model.hudOn) {
                    Text("Slingshot on")
                    Text("Off: four fingers do nothing")
                }
            }
            Section("Feedback") {
                Toggle(isOn: $set.haptics) {
                    Text("Haptics")
                    Text("A light tick as the aim changes, a firmer one as windows open")
                }
            }
            footer
        }
        .formStyle(.grouped)
    }

    private var appearance: some View {
        Form {
            Section("Arc") {
                LabeledContent {
                    slider($set.hudScale, 0.8...1.2, step: 0.05,
                           low: "Small", high: "Large", value: String(format: "%.0f%%", set.hudScale * 100))
                } label: {
                    Text("Size")
                }
                LabeledContent {
                    slider($set.glass, 0.3...1.0, step: 0.02,
                           low: "Clear", high: "Frosted", value: String(format: "%.0f%%", set.glass * 100))
                } label: {
                    Text("Glass")
                    Text("How much the resting segments blur what is behind")
                }
                Picker("Highlight", selection: $set.highlight) {
                    ForEach(AppSettings.Highlight.allCases) { Text($0.title).tag($0) }
                }
                Picker(selection: $set.stretch) {
                    Text("Off").tag(0.0)
                    Text("Subtle").tag(15.0)
                    Text("Normal").tag(30.0)
                    Text("Strong").tag(45.0)
                } label: {
                    Text("Pull stretch")
                    Text("The aimed segment stretches outward as you pull on")
                }
            }
            footer
        }
        .formStyle(.grouped)
    }

    private var footer: some View {
        HStack {
            Text("Changes apply from the next pull.")
                .font(.callout)
                .foregroundStyle(.secondary)
            Spacer()
            Button("Restore Defaults") { set.reset() }
        }
    }

    private func slider(_ v: Binding<Double>, _ r: ClosedRange<Double>, step: Double,
                        low: String, high: String, value: String) -> some View {
        HStack(spacing: 8) {
            Text(low).font(.caption).foregroundStyle(.secondary)
            Slider(value: v, in: r, step: step).frame(width: 170)
            Text(high).font(.caption).foregroundStyle(.secondary)
            Text(value).monospacedDigit().frame(width: 46, alignment: .trailing)
        }
    }
}
