package io.github.couchbridge.tv;

import android.accessibilityservice.AccessibilityService;
import android.net.LocalServerSocket;
import android.net.LocalSocket;
import android.os.PowerManager;
import android.os.SystemClock;
import android.util.Base64;
import java.util.HashSet;
import java.util.Set;
import java.nio.charset.StandardCharsets;
import android.util.SparseBooleanArray;
import android.view.InputDevice;
import android.view.KeyEvent;
import android.view.accessibility.AccessibilityEvent;
import java.io.*;
import java.util.concurrent.*;
import static android.view.KeyEvent.*;

public final class Remote extends AccessibilityService {
    private volatile Set<String> selected = new HashSet<>();
    private volatile LocalServerSocket server;
    private volatile LocalSocket peer;
    private volatile boolean running, connected;
    private Thread worker;
    private final ArrayBlockingQueue<Request> queue = new ArrayBlockingQueue<>(1);
    private final SparseBooleanArray held = new SparseBooleanArray();
    private long lastRepeat;

    private static final class Request {
        final String button;
        final long until = SystemClock.elapsedRealtime() + 300;
        boolean done, accepted;
        Request(String key) { button = key; }
        synchronized boolean finish(boolean allow) {
            if (done) return false;
            accepted = allow && SystemClock.elapsedRealtime() < until;
            done = true;
            notifyAll();
            return accepted;
        }
        synchronized boolean await() {
            try {
                while (!done) {
                    long left = until - SystemClock.elapsedRealtime();
                    if (left <= 0) break;
                    wait(left);
                }
            } catch (InterruptedException ignored) {}
            done = true;
            return accepted;
        }
    }

    @Override protected void onServiceConnected() {
        if (running) return;
        running = true;
        worker = new Thread(this::listen, "CouchBridge");
        worker.start();
    }

    // The setup tool lets the owner pick physical remotes. Never offer a typing keyboard.
    private Set<String> negotiate(BufferedReader in, OutputStream out) throws IOException {
        Set<String> available = new HashSet<>();
        StringBuilder hello = new StringBuilder("COUCHBRIDGE 1\n");
        for (int id : InputDevice.getDeviceIds()) {
            InputDevice d = InputDevice.getDevice(id);
            if (d == null || d.isVirtual() || d.getKeyboardType() == InputDevice.KEYBOARD_TYPE_ALPHABETIC)
                continue;
            if (!d.supportsSource(InputDevice.SOURCE_DPAD) &&
                    !d.hasKeys(KEYCODE_DPAD_CENTER)[0] &&
                    !d.hasKeys(KEYCODE_ENTER)[0] && !d.hasKeys(KEYCODE_MEDIA_PLAY_PAUSE)[0]) continue;
            String token = d.getDescriptor();
            if (!token.matches("[a-zA-Z0-9._:-]{1,128}") || !available.add(token)) continue;
            String label = Base64.encodeToString(d.getName().getBytes(StandardCharsets.UTF_8), Base64.NO_WRAP);
            hello.append("DEVICE ").append(token).append(" ").append(label).append("\n");
        }
        out.write(hello.append("END\n").toString().getBytes(StandardCharsets.US_ASCII));
        String answer = in.readLine();
        if (answer == null || !answer.startsWith("USE ")) throw new EOFException();
        Set<String> devices = new HashSet<>();
        for (String token : answer.substring(4).split(",")) {
            if (!available.contains(token)) throw new IOException("Unknown remote");
            devices.add(token);
        }
        if (devices.isEmpty()) throw new EOFException();
        return devices;
    }

    private void listen() {
        while (running) {
            try {
                server = new LocalServerSocket("io.github.couchbridge.v1");
                while (running) {
                    try (LocalSocket s = server.accept()) {
                        // Only adbd (shell) may connect. There is no TCP listener on the TV.
                        if (s.getPeerCredentials().getUid() != 2000) continue;
                        peer = s;
                        s.setSoTimeout(1500);
                        BufferedReader in = new BufferedReader(new InputStreamReader(s.getInputStream(),"US-ASCII"));
                        OutputStream out = s.getOutputStream();
                        selected = negotiate(in, out);
                        while (running) {
                            Request r = queue.poll(connected ? 1600 : 0, TimeUnit.MILLISECONDS);
                            String line = r == null ? "PING" : "KEY " + r.button;
                            out.write((line+"\n").getBytes("US-ASCII"));
                            String reply = in.readLine();
                            if (reply == null) throw new EOFException();
                            if (r == null) {
                                connected = reply.equals("READY");
                            } else {
                                boolean commit = r.finish(reply.equals("ALLOW"));
                                out.write((commit ? "SEND\n" : "DROP\n").getBytes("US-ASCII"));
                            }
                            if (!connected) Thread.sleep(950);
                        }
                    } catch (IOException e) {
                        if (!running) return;
                    } finally {
                        connected = false;
                        peer = null;
                        Request pending = queue.poll();
                        if (pending != null) pending.finish(false);
                    }
                }
            } catch (IOException e) {
                SystemClock.sleep(1500);
            } catch (InterruptedException e) { return; }
        }
    }

    private static String name(int code) {
        switch (code) {
            case KEYCODE_DPAD_UP: return "UP";
            case KEYCODE_DPAD_DOWN: return "DOWN";
            case KEYCODE_DPAD_LEFT: return "LEFT";
            case KEYCODE_DPAD_RIGHT: return "RIGHT";
            case KEYCODE_ENTER: case KEYCODE_DPAD_CENTER: case KEYCODE_BUTTON_A: return "OK";
            case KEYCODE_BACK: case KEYCODE_ESCAPE: case KEYCODE_BUTTON_B: return "BACK";
            case KEYCODE_MEDIA_PLAY_PAUSE: return "PLAY_PAUSE";
            case KEYCODE_MEDIA_PAUSE: return "PAUSE";
            case KEYCODE_MEDIA_PLAY: return "PLAY";
            case KEYCODE_MEDIA_REWIND: return "REWIND";
            case KEYCODE_MEDIA_FAST_FORWARD: return "FAST_FORWARD";
            case KEYCODE_MEDIA_NEXT: return "NEXT";
            case KEYCODE_MEDIA_PREVIOUS: return "PREVIOUS";
            case KEYCODE_CHANNEL_UP: return "CHANNEL_UP";
            case KEYCODE_CHANNEL_DOWN: return "CHANNEL_DOWN";
            case KEYCODE_MENU: return "MENU";
            case KEYCODE_PROG_RED: return "RED";
            case KEYCODE_PROG_GREEN: return "GREEN";
            case KEYCODE_PROG_YELLOW: return "YELLOW";
            case KEYCODE_PROG_BLUE: return "BLUE";
            default: return null;
        }
    }
    @Override protected boolean onKeyEvent(KeyEvent event) {
        String key = name(event.getKeyCode());
        if (key == null || event.getDeviceId() < 0) return false;
        InputDevice dev = event.getDevice();
        if (dev == null || dev.isVirtual() || !selected.contains(dev.getDescriptor())) return false;
        int code = event.getKeyCode();
        boolean wasHeld = held.get(code);
        if (event.getAction() == ACTION_UP) {
            held.delete(code);
            return wasHeld;
        }
        if (event.getAction() != ACTION_DOWN) return false;
        boolean repeat = event.getRepeatCount() > 0;
        if (!repeat) held.delete(code);
        if (repeat && !wasHeld) return false;
        if (repeat && (code < KEYCODE_DPAD_UP || code > KEYCODE_DPAD_RIGHT ||
                SystemClock.uptimeMillis() - lastRepeat < 130)) return true;
        if (!connected || !getSystemService(PowerManager.class).isInteractive()) return repeat;
        if (SystemClock.uptimeMillis() - event.getEventTime() > 350) return repeat;
        Request r = new Request(key);
        lastRepeat = SystemClock.uptimeMillis();
        boolean sent = queue.offer(r) && r.await();
        if (sent) held.put(code, true);
        return sent || repeat;
    }
    @Override public void onAccessibilityEvent(AccessibilityEvent event) {}
    @Override public void onInterrupt() {}
    @Override public void onDestroy() {
        running = connected = false;
        if (worker != null) worker.interrupt();
        try { if (server != null) server.close(); } catch (IOException ignored) {}
        try { if (peer != null) peer.close(); } catch (IOException ignored) {}
        super.onDestroy();
    }
}
