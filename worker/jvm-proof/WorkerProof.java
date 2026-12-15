// Amulator JVM worker proof (M1 minus Robolectric) + fixture lane.
//
// Proves only: a supervised JVM process speaking the exact wire format in
// src/render_bridge/protocol.py (4-byte BE length + UTF-8 JSON, 16 MiB cap),
// stdout reserved for frames, logs on stderr, handshake + shutdown, and
// (2026-12-15) serving a transcribed tree fixture: load_fixture reads the
// fixture file, render_screen returns it verbatim, act resolves a
// test_tag/text selector against it and reports bounds.
// It does NOT load Robolectric, Android, or any app; act executes nothing
// in Android (executed:false, engine:"fixture-json"). Handshake says so.
// JSON handling is deliberately minimal (regex extraction) — proof grade,
// not the production worker parser. See ROBOLECTRIC-ATTEMPT.md for why
// the real Robolectric lane is still blocked on this VM.
import java.io.*;
import java.nio.charset.StandardCharsets;
import java.nio.file.*;
import java.security.MessageDigest;
import java.util.HexFormat;
import java.util.regex.*;

public class WorkerProof {
    static final int MAX_FRAME = 16 * 1024 * 1024;
    static final Pattern METHOD = Pattern.compile("\"method\"\\s*:\\s*\"([^\"]+)\"");
    static final Pattern ID = Pattern.compile("\"id\"\\s*:\\s*\"([^\"]*)\"");
    static String fixtureJson = null;   // verbatim fixture document text
    static String fixtureName = null;

    public static void main(String[] args) throws Exception {
        InputStream in = new BufferedInputStream(System.in);
        OutputStream out = new BufferedOutputStream(System.out);
        System.err.println("worker-proof: booted java=" + System.getProperty("java.version"));
        byte[] header = new byte[4];
        while (true) {
            int n = readFully(in, header);
            if (n == 0) return;               // clean EOF: host closed pipe
            if (n < 4) { System.err.println("worker-proof: truncated header"); System.exit(2); }
            int len = ((header[0] & 0xff) << 24) | ((header[1] & 0xff) << 16)
                    | ((header[2] & 0xff) << 8) | (header[3] & 0xff);
            if (len <= 0 || len > MAX_FRAME) {
                System.err.println("worker-proof: invalid frame length " + len);
                System.exit(2);               // drop connection, recycle worker
            }
            byte[] body = new byte[len];
            if (readFully(in, body) < len) { System.err.println("worker-proof: truncated body"); System.exit(2); }
            String req = new String(body, StandardCharsets.UTF_8);
            String method = group(METHOD, req), id = group(ID, req);
            boolean shutdown = "shutdown".equals(method);
            String resp = dispatch(method == null ? "" : method, id, req);
            byte[] payload = resp.getBytes(StandardCharsets.UTF_8);
            out.write(new byte[]{(byte)(payload.length >>> 24), (byte)(payload.length >>> 16),
                                 (byte)(payload.length >>> 8), (byte) payload.length});
            out.write(payload);
            out.flush();
            if (shutdown) { System.err.println("worker-proof: shutdown clean"); return; }
        }
    }

    static String dispatch(String method, String id, String req) throws Exception {
        switch (method) {
            case "handshake": return ok(id,
                "\"worker\":\"jvm-proof\",\"protocol_version\":1,"
                + "\"java_version\":\"" + System.getProperty("java.version") + "\","
                + "\"robolectric_available\":false,\"android_available\":false,"
                + "\"fixture_loaded\":" + (fixtureJson != null) + ","
                + "\"capabilities\":{\"interactive_actions\":false,"
                + "\"fixture_tree\":true,\"screenshot_fidelity\":\"none\"}");
            case "shutdown": return ok(id, "\"ok\":true");
            case "load_fixture": return loadFixture(id, req);
            case "render_screen":
                if (fixtureJson == null) return err(id, "FIXTURE_NOT_LOADED",
                    "load_fixture first; no Robolectric render exists in jvm-proof");
                return "{\"id\":\"" + esc(id) + "\",\"result\":{\"engine\":\"fixture-json\","
                    + "\"live_android\":false,\"is_sample_data\":true,"
                    + "\"fixture\":\"" + esc(fixtureName) + "\",\"doc\":" + fixtureJson + "}}";
            case "act": return act(id, req);
            default: return err(id, "WORKER_METHOD_UNIMPLEMENTED",
                "jvm-proof implements handshake/load_fixture/render_screen/act(fixture)/shutdown; Robolectric worker is M1-M3 spike work");
        }
    }

    static String loadFixture(String id, String req) throws Exception {
        String path = group(Pattern.compile("\"path\"\\s*:\\s*\"([^\"]+)\""), req);
        if (path == null) return err(id, "INVALID_ARGUMENT", "load_fixture requires params.path");
        byte[] bytes;
        try { bytes = Files.readAllBytes(Path.of(path)); }
        catch (IOException e) { return err(id, "FIXTURE_NOT_FOUND", esc(e.getMessage())); }
        fixtureJson = new String(bytes, StandardCharsets.UTF_8);
        fixtureName = group(Pattern.compile("\"fixture\"\\s*:\\s*\"([^\"]+)\""), fixtureJson);
        int nodes = countOccurrences(fixtureJson, "\"role\"");
        String sha = HexFormat.of().formatHex(MessageDigest.getInstance("SHA-256").digest(bytes));
        System.err.println("worker-proof: fixture loaded name=" + fixtureName + " nodes~" + nodes);
        return ok(id, "\"engine\":\"fixture-json\",\"live_android\":false,"
            + "\"fixture\":\"" + esc(fixtureName) + "\",\"bytes\":" + bytes.length
            + ",\"sha256\":\"" + sha + "\",\"node_count\":" + nodes);
    }

    // Selector resolution over fixture JSON only. Nothing is tapped/typed
    // in any Android runtime; result is explicit about that.
    static String act(String id, String req) {
        if (fixtureJson == null) return err(id, "FIXTURE_NOT_LOADED", "load_fixture first");
        String action = group(Pattern.compile("\"action\"\\s*:\\s*\"([^\"]+)\""), req);
        String tag = group(Pattern.compile("\"test_tag\"\\s*:\\s*\"([^\"]+)\""), req);
        String text = group(Pattern.compile("\"text\"\\s*:\\s*\"([^\"]+)\""), req);
        if (tag == null && text == null)
            return err(id, "INVALID_ARGUMENT", "act requires selector.test_tag or selector.text");
        Pattern needle = Pattern.compile(tag != null
            ? "\"test_tag\"\\s*:\\s*\"" + Pattern.quote(tag) + "\""
            : "\"text\"\\s*:\\s*\"" + Pattern.quote(text) + "\"");
        Matcher m = needle.matcher(fixtureJson);
        if (!m.find()) return err(id, "ELEMENT_NOT_FOUND", "selector matched 0 fixture nodes");
        int at = m.start();
        if (m.find()) return err(id, "AMBIGUOUS_SELECTOR", "selector matched >1 fixture nodes");
        // Bounds may precede the tag (sorted keys); take the nearest
        // bounds object at-or-before the match within a small window.
        int winStart = Math.max(0, at - 600);
        Matcher b = Pattern.compile("\"bounds\"\\s*:\\s*\\{([^}]+)\\}")
            .matcher(fixtureJson.substring(winStart,
                     Math.min(fixtureJson.length(), at + 600)));
        String bounds = "null";
        while (b.find()) {
            if (winStart + b.start() > at && !"null".equals(bounds)) break;
            String o = b.group(1);
            bounds = "{\"left\":" + num(o, "left") + ",\"top\":" + num(o, "top")
                   + ",\"right\":" + num(o, "right") + ",\"bottom\":" + num(o, "bottom") + "}";
            if (winStart + b.start() > at) break;
        }
        return ok(id, "\"engine\":\"fixture-json\",\"executed\":false,\"live_android\":false,"
            + "\"action\":\"" + esc(action) + "\",\"target_test_tag\":"
            + (tag == null ? "null" : "\"" + esc(tag) + "\"")
            + ",\"target_bounds\":" + bounds);
    }

    static String num(String obj, String key) {
        String v = group(Pattern.compile(
            "\"" + key + "\"\\s*:\\s*(\\d+)"), obj);
        return v == null ? "0" : v;
    }
    static String ok(String id, String resultBody) {
        return "{\"id\":\"" + esc(id) + "\",\"result\":{" + resultBody + "}}";
    }
    static String err(String id, String code, String hint) {
        return "{\"id\":\"" + esc(id) + "\",\"error\":{\"code\":\"" + code
            + "\",\"hint\":\"" + esc(hint) + "\"}}";
    }
    static int countOccurrences(String s, String sub) {
        int n = 0, i = 0;
        while ((i = s.indexOf(sub, i)) >= 0) { n++; i += sub.length(); }
        return n;
    }
    static int readFully(InputStream in, byte[] buf) throws IOException {
        int off = 0;
        while (off < buf.length) {
            int r = in.read(buf, off, buf.length - off);
            if (r < 0) break;
            off += r;
        }
        return off;
    }
    static String group(Pattern p, String s) {
        Matcher m = p.matcher(s);
        return m.find() ? m.group(1) : null;
    }
    static String esc(String s) {
        return s == null ? "" : s.replace("\\", "\\\\").replace("\"", "\\\"");
    }
}
