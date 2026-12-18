import Foundation
import Vision
import AppKit
// usage: ocr <image> ... ; prints "<file>\t<text>" for each recognised line
for path in CommandLine.arguments.dropFirst() {
    guard let img = NSImage(contentsOfFile: path), let cg = img.cgImage(forProposedRect: nil, context: nil, hints: nil) else { continue }
    let req = VNRecognizeTextRequest()
    req.recognitionLevel = .accurate
    req.usesLanguageCorrection = false
    try? VNImageRequestHandler(cgImage: cg, options: [:]).perform([req])
    for o in (req.results ?? []) {
        if let c = o.topCandidates(1).first { print("\((path as NSString).lastPathComponent)\t\(c.string)") }
    }
}
