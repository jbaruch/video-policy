// Apple Vision and Core Image requests for talk-shorts. macOS only.
//
//   swift vision.swift people <frames-dir>     every *.jpg in name order
//   swift vision.swift qr <image>...           QR payloads per image
//   swift vision.swift make-qr <url> <png>     write a black-on-white QR PNG
//
// Stdout: one JSON value. `people` rows are {file, faces, bodies}: face and
// upper-body boxes [{x, y, w, h, confidence}] in normalized top-left coordinates. `qr` rows are {file,
// payloads: [string]}. A frame Vision cannot read is a row with `error`.
// `make-qr` prints {output, side}: error correction M, a four-module quiet zone,
// square of at most QR_SIDE pixels. A bad mode, unreadable input or failed write exits 2
// with a message on stderr.
import CoreImage
import Foundation
import ImageIO
import UniformTypeIdentifiers
import Vision

let QR_SIDE = 1024

func fail(_ message: String) -> Never {
    FileHandle.standardError.write((message + "\n").data(using: .utf8)!)
    exit(2)
}

func emit(_ value: Any) {
    do {
        FileHandle.standardOutput.write(try JSONSerialization.data(withJSONObject: value, options: [.sortedKeys]))
    } catch {
        fail("cannot encode the result: \(error)")
    }
}

func box(_ b: CGRect, _ confidence: Float) -> [String: Double] {
    ["x": b.minX, "y": 1 - b.maxY, "w": b.width, "h": b.height, "confidence": Double(confidence)]
}

func makeQR(_ text: String, _ output: String) {
    guard let filter = CIFilter(name: "CIQRCodeGenerator") else { fail("Core Image has no QR generator") }
    filter.setValue(Data(text.utf8), forKey: "inputMessage")
    filter.setValue("M", forKey: "inputCorrectionLevel")
    guard let code = filter.outputImage else { fail("Core Image produced no QR image for \(text)") }
    // Core Image adds a one-module margin; pad to four modules on each side.
    let modules = code.extent.width + 6
    let scale = (Double(QR_SIDE) / modules).rounded(.down)
    let side = Int(scale * modules)
    let white = CIImage(color: .white).cropped(to: CGRect(x: 0, y: 0, width: side, height: side))
    let offset = 3 * scale
    let placed = code.samplingNearest()
        .transformed(by: CGAffineTransform(scaleX: scale, y: scale))
        .transformed(by: CGAffineTransform(translationX: offset, y: offset))
        .composited(over: white)
    let context = CIContext()
    guard let image = context.createCGImage(placed, from: CGRect(x: 0, y: 0, width: side, height: side)),
          let target = CGImageDestinationCreateWithURL(URL(fileURLWithPath: output) as CFURL, UTType.png.identifier as CFString, 1, nil)
    else { fail("cannot write \(output)") }
    CGImageDestinationAddImage(target, image, nil)
    guard CGImageDestinationFinalize(target) else { fail("cannot write \(output)") }
    emit(["output": output, "side": side])
}

let args = Array(CommandLine.arguments.dropFirst())
guard let mode = args.first else { fail("usage: vision.swift people <dir> | qr <image>... | make-qr <url> <png>") }

switch mode {
case "people":
    guard args.count == 2 else { fail("usage: vision.swift people <frames-dir>") }
    let folder = URL(fileURLWithPath: args[1])
    let listing: [URL]
    do {
        listing = try FileManager.default.contentsOfDirectory(at: folder, includingPropertiesForKeys: nil)
    } catch {
        fail("cannot list \(folder.path): \(error)")
    }
    var rows: [[String: Any]] = []
    for path in listing.filter({ $0.pathExtension == "jpg" }).sorted(by: { $0.lastPathComponent < $1.lastPathComponent }) {
        let faces = VNDetectFaceRectanglesRequest()
        let bodies = VNDetectHumanRectanglesRequest()
        bodies.upperBodyOnly = true
        do {
            try VNImageRequestHandler(url: path, options: [:]).perform([faces, bodies])
            rows.append([
                "file": path.lastPathComponent,
                "faces": (faces.results ?? []).map { box($0.boundingBox, $0.confidence) },
                "bodies": (bodies.results ?? []).map { box($0.boundingBox, $0.confidence) },
            ])
        } catch {
            rows.append(["file": path.lastPathComponent, "error": String(describing: error)])
        }
    }
    emit(rows)
case "qr":
    guard args.count >= 2 else { fail("usage: vision.swift qr <image>...") }
    var rows: [[String: Any]] = []
    for path in args.dropFirst() {
        let request = VNDetectBarcodesRequest()
        request.symbologies = [.qr]
        do {
            try VNImageRequestHandler(url: URL(fileURLWithPath: path), options: [:]).perform([request])
            rows.append(["file": path, "payloads": (request.results ?? []).compactMap { $0.payloadStringValue }])
        } catch {
            rows.append(["file": path, "error": String(describing: error)])
        }
    }
    emit(rows)
case "make-qr":
    guard args.count == 3 else { fail("usage: vision.swift make-qr <url> <png>") }
    makeQR(args[1], args[2])
default:
    fail("unknown mode \(mode) — use people, qr or make-qr")
}
