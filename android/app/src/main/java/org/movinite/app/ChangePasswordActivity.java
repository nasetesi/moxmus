package org.movinite.app;

import android.app.Activity;
import android.content.Intent;
import android.os.Bundle;
import android.os.Handler;
import android.os.Looper;
import android.view.inputmethod.InputMethodManager;
import android.webkit.CookieManager;
import android.widget.Button;
import android.widget.CheckBox;
import android.widget.EditText;
import android.widget.TextView;

import org.json.JSONObject;

/**
 * 2.5.0: "Choose a new password" after signing in with a temporary password (the server answers 403 must_change_pw to
 * everything else until this is done). "Sign out my other devices" is ticked by default; this device stays signed in with
 * a fresh session. Passwords are never stored or logged.
 */
public class ChangePasswordActivity extends Activity {
    private EditText cur, pw1, pw2;
    private CheckBox others;
    private TextView error;
    private Button save;
    private String server;
    private final Handler ui = new Handler(Looper.getMainLooper());

    @Override
    protected void onCreate(Bundle b) {
        super.onCreate(b);
        setContentView(R.layout.activity_change_password);
        server = Prefs.serverUrl(this);
        if (server == null) { startActivity(SetupActivity.firstRun(this)); finish(); return; }
        cur = findViewById(R.id.cp_current);
        pw1 = findViewById(R.id.cp_new);
        pw2 = findViewById(R.id.cp_new2);
        others = findViewById(R.id.cp_others);
        error = findViewById(R.id.cp_error);
        save = findViewById(R.id.cp_save);
        save.setOnClickListener(v -> submit());
        pw2.setOnEditorActionListener((v, id, ev) -> { submit(); return true; });
    }

    @Override
    public void onBackPressed() {
        // The server won't let this account do anything else yet; leaving means signing out of this device.
        Session.clear(server);
        startActivity(new Intent(this, LoginActivity.class).addFlags(Intent.FLAG_ACTIVITY_NEW_TASK | Intent.FLAG_ACTIVITY_CLEAR_TASK));
        finish();
    }

    private void submit() {
        final String c = cur.getText().toString(), p1 = pw1.getText().toString(), p2 = pw2.getText().toString();
        final boolean out = others.isChecked();
        error.setText("");
        if (c.isEmpty()) { error.setText("Enter the temporary password you just signed in with"); cur.requestFocus(); return; }
        if (p1.length() < 8) { error.setText("The new password must be at least 8 characters"); pw1.requestFocus(); return; }
        if (!p1.equals(p2)) { error.setText("The passwords do not match"); pw2.requestFocus(); return; }
        InputMethodManager imm = (InputMethodManager) getSystemService(INPUT_METHOD_SERVICE);
        if (imm != null && getCurrentFocus() != null) imm.hideSoftInputFromWindow(getCurrentFocus().getWindowToken(), 0);
        save.setEnabled(false);
        final String cookie = CookieManager.getInstance().getCookie(server);
        new Thread(() -> {
            JSONObject body = new JSONObject();
            try { body.put("current_password", c); body.put("new_password", p1); body.put("sign_out_others", out); } catch (Exception ignore) { }
            final PasswordApi.Result r = PasswordApi.call(server, "POST", "/api/me/password", body, cookie);
            ui.post(() -> {
                if (isFinishing()) return;
                save.setEnabled(true);
                if (!r.ok()) { error.setText(PasswordApi.message(r)); return; }
                CookieManager cm = CookieManager.getInstance();          // the server made a fresh session for this device
                cm.setAcceptCookie(true);
                for (String v : r.cookies) cm.setCookie(server, v);
                cm.flush();
                cur.setText(""); pw1.setText(""); pw2.setText("");
                Intent i = new Intent(this, MainActivity.class);
                i.setAction(MainActivity.ACTION_OPEN);
                i.addFlags(Intent.FLAG_ACTIVITY_NEW_TASK | Intent.FLAG_ACTIVITY_CLEAR_TASK);
                startActivity(i);
                finish();
            });
        }).start();
    }
}
