package org.movinite.app;

import android.app.Activity;
import android.content.Intent;
import android.os.Bundle;
import android.os.Handler;
import android.os.Looper;
import android.view.View;
import android.view.inputmethod.InputMethodManager;
import android.webkit.CookieManager;
import android.widget.Button;
import android.widget.EditText;
import android.widget.TextView;

import org.json.JSONObject;

/**
 * 2.5.0: Forgot password (server 2.7.0). Step 1: username or email -> the server emails a link and an 8-letter code (or says
 * to ask the admin when it cannot send mail). Step 2: type the 8-letter code and a new password. The reset signs this device
 * in; the other devices of that account are signed out by the server. The code and password are never stored or logged.
 */
public class ForgotPasswordActivity extends Activity {
    private TextView info, error, ok, forUser;
    private EditText ident, code, pw1, pw2;
    private View stage1, stage2;
    private Button send, haveCode, reset, back;
    private String server;
    private boolean mailMode = false;
    private String previewCode = "";
    private final Handler ui = new Handler(Looper.getMainLooper());

    @Override
    protected void onCreate(Bundle b) {
        super.onCreate(b);
        setContentView(R.layout.activity_forgot);
        server = Prefs.serverUrl(this);
        if (server == null) { startActivity(SetupActivity.firstRun(this)); finish(); return; }
        info = findViewById(R.id.fp_info);
        error = findViewById(R.id.fp_error);
        ok = findViewById(R.id.fp_ok);
        forUser = findViewById(R.id.fp_for);
        ident = findViewById(R.id.fp_ident);
        code = findViewById(R.id.fp_code);
        pw1 = findViewById(R.id.fp_pw1);
        pw2 = findViewById(R.id.fp_pw2);
        stage1 = findViewById(R.id.fp_stage1);
        stage2 = findViewById(R.id.fp_stage2);
        send = findViewById(R.id.fp_send);
        haveCode = findViewById(R.id.fp_havecode);
        reset = findViewById(R.id.fp_reset);
        back = findViewById(R.id.fp_back);
        back.setOnClickListener(v -> { if (stage2.getVisibility() == View.VISIBLE) showStage1(); else finish(); });
        haveCode.setOnClickListener(v -> showStage2());
        send.setOnClickListener(v -> sendEmail());
        reset.setOnClickListener(v -> doReset());
        showStage1();
        // does this server send mail? (public: /api/setup-status says password_reset: "mail" | "ask_admin")
        new Thread(() -> {
            PasswordApi.Result r = PasswordApi.call(server, "GET", "/api/setup-status", null, null);
            final boolean mail = r.ok() && r.json != null && "mail".equals(r.json.optString("password_reset"));
            ui.post(() -> { if (isFinishing()) return; mailMode = mail; showStage1(); });
        }).start();
    }

    private void showStage1() {
        stage1.setVisibility(View.VISIBLE);
        stage2.setVisibility(View.GONE);
        error.setText("");
        ok.setText("");
        findViewById(R.id.fp_ident_box).setVisibility(mailMode ? View.VISIBLE : View.GONE);
        send.setVisibility(mailMode ? View.VISIBLE : View.GONE);
        info.setText(mailMode
                ? "Enter your username or email. If the account has an email address on file, we'll send a link and an 8-letter code. It works for one hour."
                : "This server can't send email yet. Ask the person who runs it to reset your password. They will give you a temporary password, or a link and an 8-letter code.");
        back.setText("Back to sign in");
    }

    private void showStage2() {
        stage1.setVisibility(View.GONE);
        stage2.setVisibility(View.VISIBLE);
        forUser.setText("");
        error.setText("");
        ok.setText("");
        info.setText("Type the 8 letters from the email, or from the person who runs this server, and choose a new password. Your other devices will be signed out.");
        back.setText("Back");
        code.requestFocus();
    }

    private void hideKeyboard() {
        InputMethodManager imm = (InputMethodManager) getSystemService(INPUT_METHOD_SERVICE);
        if (imm != null && getCurrentFocus() != null) imm.hideSoftInputFromWindow(getCurrentFocus().getWindowToken(), 0);
    }

    private void busy(boolean on) {
        send.setEnabled(!on); reset.setEnabled(!on); haveCode.setEnabled(!on);
    }

    private void sendEmail() {
        final String id = ident.getText().toString().trim();
        error.setText(""); ok.setText("");
        if (id.isEmpty()) { error.setText("Enter your username or email"); ident.requestFocus(); return; }
        hideKeyboard();
        busy(true);
        new Thread(() -> {
            JSONObject body = new JSONObject();
            try { body.put("username", id); } catch (Exception ignore) { }
            final PasswordApi.Result r = PasswordApi.call(server, "POST", "/api/password-reset", body, null);
            ui.post(() -> {
                if (isFinishing()) return;
                busy(false);
                if (r.ok()) {
                    String m = r.json != null ? r.json.optString("message", "") : "";
                    ok.setText((m.isEmpty() ? "If that account has an email address on file, we sent a message." : m)
                            + " Open the link in the email, or press I have a code and type the 8 letters.");
                } else error.setText(PasswordApi.message(r));
            });
        }).start();
    }

    private void doReset() {
        final String c = PasswordApi.normalizeCode(code.getText().toString());
        final String p1 = pw1.getText().toString(), p2 = pw2.getText().toString();
        error.setText("");
        if (c.isEmpty()) { error.setText("The code is 8 letters or numbers, like ABCD-EFGH"); code.requestFocus(); return; }
        if (p1.length() < 8) { error.setText("The password must be at least 8 characters"); pw1.requestFocus(); return; }
        if (!p1.equals(p2)) { error.setText("The passwords do not match"); pw2.requestFocus(); return; }
        hideKeyboard();
        busy(true);
        new Thread(() -> {
            JSONObject body = new JSONObject();
            try { body.put("new_password", p1); } catch (Exception ignore) { }
            final PasswordApi.Result r = PasswordApi.call(server, "POST", "/api/password-reset/" + c + "/confirm", body, null);
            ui.post(() -> {
                if (isFinishing()) return;
                busy(false);
                if (!r.ok()) { error.setText(PasswordApi.message(r)); return; }
                if (PasswordApi.sessionCookie(r.cookies) == null) { error.setText("The password was changed, but the server didn't start a session. Sign in with your new password."); return; }
                CookieManager cm = CookieManager.getInstance();          // hand the session to the WebView
                cm.setAcceptCookie(true);
                for (String v : r.cookies) cm.setCookie(server, v);
                cm.flush();
                code.setText(""); pw1.setText(""); pw2.setText("");
                Intent i = new Intent(this, MainActivity.class);
                i.setAction(MainActivity.ACTION_OPEN);
                i.addFlags(Intent.FLAG_ACTIVITY_NEW_TASK | Intent.FLAG_ACTIVITY_CLEAR_TASK);
                startActivity(i);
                finish();
            });
        }).start();
    }
}
