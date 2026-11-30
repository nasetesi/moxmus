package org.movinite.app;

import android.app.Activity;
import android.app.AlertDialog;
import android.content.Intent;
import android.content.pm.PackageInfo;
import android.os.Build;
import android.os.Bundle;
import android.os.Handler;
import android.os.Looper;
import android.text.InputFilter;
import android.text.InputType;
import android.widget.EditText;
import android.widget.Switch;
import android.widget.TextView;
import android.widget.Toast;

import org.json.JSONObject;

/**
 * 2.8.0: phone Account screen — user, server, App version, Server version,
 * playback prefs, Change server, Approve a TV, hand-off to Movinite Settings,
 * and Sign out. Televisions keep {@link TvSettingsActivity}.
 */
public class PhoneSettingsActivity extends Activity {
    private final Handler ui = new Handler(Looper.getMainLooper());
    private TextView userValue, serverValue, appVersionValue, serverVersionValue;
    private Switch skipIntro, skipCredits, useWebPlayer;
    private boolean prefsReady;

    @Override
    protected void onCreate(Bundle b) {
        super.onCreate(b);
        setContentView(R.layout.activity_phone_settings);
        userValue = findViewById(R.id.user_value);
        serverValue = findViewById(R.id.server_value);
        appVersionValue = findViewById(R.id.app_version_value);
        serverVersionValue = findViewById(R.id.server_version_value);
        skipIntro = findViewById(R.id.skip_intro);
        skipCredits = findViewById(R.id.skip_credits);
        useWebPlayer = findViewById(R.id.use_web_player);

        String host = PhoneSettings.hostOf(Prefs.serverUrl(this));
        serverValue.setText(PhoneSettings.serverLabel(null, host));
        userValue.setText(getIntent().getStringExtra(MainActivity.EXTRA_TV_USER) != null
                ? getIntent().getStringExtra(MainActivity.EXTRA_TV_USER)
                : "Signed in");
        appVersionValue.setText(PhoneSettings.appVersionLabel(versionName(), versionCode()));
        serverVersionValue.setText(PhoneSettings.serverVersionLabel(null));

        findViewById(R.id.change_server).setOnClickListener(v ->
                startActivity(new Intent(this, SetupActivity.class)));
        findViewById(R.id.approve_tv).setOnClickListener(v -> promptApproveTv());
        findViewById(R.id.open_settings_app).setOnClickListener(v -> openSettingsApp());
        findViewById(R.id.sign_out).setOnClickListener(v -> confirmSignOut());
        skipIntro.setOnCheckedChangeListener((b1, on) -> saveSkip("auto_skip_intro", on));
        skipCredits.setOnCheckedChangeListener((b1, on) -> saveSkip("auto_skip_credits", on));
        useWebPlayer.setChecked(Prefs.useWebPlayer(this));
        useWebPlayer.setOnCheckedChangeListener((b1, on) -> Prefs.setUseWebPlayer(this, on));
        refreshFromServer();
    }

    @Override
    protected void onResume() {
        super.onResume();
        String now = Prefs.serverUrl(this);
        String started = getIntent().getStringExtra(MainActivity.EXTRA_TV_SERVER);
        if (started != null && now != null && !started.equals(now)) {
            finish();
            return;
        }
        refreshFromServer();
    }

    private void openSettingsApp() {
        if (SettingsHandoff.launch(this, SettingsApp.DEST_HOME)) return;
        new AlertDialog.Builder(this)
                .setTitle(R.string.phone_open_settings_app)
                .setMessage(SettingsApp.notInstalledMessage(SettingsApp.DEST_HOME))
                .setPositiveButton(android.R.string.ok, null)
                .show();
    }

    private void confirmSignOut() {
        new AlertDialog.Builder(this)
                .setTitle(R.string.phone_sign_out_confirm_title)
                .setMessage(R.string.phone_sign_out_confirm)
                .setNegativeButton(R.string.phone_sign_out_cancel, null)
                .setPositiveButton(R.string.phone_sign_out, (d, w) -> doSignOut())
                .show();
    }

    private void doSignOut() {
        Intent i = new Intent(this, MainActivity.class);
        i.setAction(MainActivity.ACTION_SIGN_OUT);
        i.addFlags(Intent.FLAG_ACTIVITY_SINGLE_TOP | Intent.FLAG_ACTIVITY_CLEAR_TOP);
        startActivity(i);
        finish();
    }

    private void promptApproveTv() {
        final EditText input = new EditText(this);
        input.setHint(R.string.phone_approve_tv_hint);
        input.setInputType(InputType.TYPE_TEXT_FLAG_CAP_CHARACTERS | InputType.TYPE_TEXT_FLAG_NO_SUGGESTIONS);
        input.setFilters(new InputFilter[] { new InputFilter.AllCaps(), new InputFilter.LengthFilter(8) });
        new AlertDialog.Builder(this)
                .setTitle(R.string.phone_approve_tv_title)
                .setMessage(R.string.phone_approve_tv_hint)
                .setView(input)
                .setNegativeButton(R.string.phone_sign_out_cancel, null)
                .setPositiveButton(R.string.phone_approve_tv_continue, (d, w) -> {
                    String code = input.getText() == null ? "" : input.getText().toString().toUpperCase().replaceAll("[^A-Z0-9]", "");
                    if (code.length() != 6) {
                        Toast.makeText(this, "Enter the 6-character code from the TV", Toast.LENGTH_LONG).show();
                        return;
                    }
                    lookupAndApprove(code);
                })
                .show();
    }

    private void lookupAndApprove(String code) {
        new Thread(() -> {
            try {
                ServerApi api = new ServerApi(this);
                JSONObject info = api.getJson("/api/pair/info?code=" + java.net.URLEncoder.encode(code, "UTF-8"));
                String device = info.optString("device", "A television");
                ui.post(() -> {
                    if (isFinishing()) return;
                    new AlertDialog.Builder(this)
                            .setTitle(R.string.phone_approve_tv_title)
                            .setMessage("Sign in on " + device + "? The TV will stay signed in until you sign out on it.")
                            .setNegativeButton(R.string.phone_sign_out_cancel, null)
                            .setPositiveButton("Approve", (d, w) -> doApprove(code, device))
                            .show();
                });
            } catch (Exception e) {
                ui.post(() -> Toast.makeText(this, e.getMessage() != null ? e.getMessage() : "That code is not valid or has expired", Toast.LENGTH_LONG).show());
            }
        }).start();
    }

    private void doApprove(String code, String device) {
        new Thread(() -> {
            try {
                ServerApi api = new ServerApi(this);
                JSONObject body = new JSONObject();
                body.put("code", code);
                api.postJson("/api/pair/approve", body);
                ui.post(() -> Toast.makeText(this, "You're signed in on " + device, Toast.LENGTH_LONG).show());
            } catch (Exception e) {
                ui.post(() -> Toast.makeText(this, e.getMessage() != null ? e.getMessage() : "Could not approve this TV", Toast.LENGTH_LONG).show());
            }
        }).start();
    }

    private void saveSkip(String key, boolean on) {
        if (!prefsReady) return;
        new Thread(() -> {
            try {
                ServerApi api = new ServerApi(this);
                JSONObject body = new JSONObject();
                body.put(key, on ? 1 : 0);
                api.putJson("/api/me/prefs", body);
            } catch (Exception e) {
                ui.post(() -> {
                    prefsReady = false;
                    if ("auto_skip_intro".equals(key)) skipIntro.setChecked(!on);
                    else skipCredits.setChecked(!on);
                    prefsReady = true;
                    Toast.makeText(this, e.getMessage() != null ? e.getMessage() : "Couldn't save", Toast.LENGTH_LONG).show();
                });
            }
        }).start();
    }

    private void refreshFromServer() {
        final String host = PhoneSettings.hostOf(Prefs.serverUrl(this));
        new Thread(() -> {
            String user = "Signed in";
            String serverName = null;
            String serverVer = "";
            boolean intro = false, credits = false;
            try {
                ServerApi api = new ServerApi(this);
                JSONObject me = api.getJson("/api/me");
                user = PhoneSettings.userLabel(me.optString("name", null), me.optString("username", null));
                serverVer = me.optString("version", "");
                intro = me.optInt("auto_skip_intro", me.optBoolean("auto_skip_intro") ? 1 : 0) != 0;
                credits = me.optInt("auto_skip_credits", me.optBoolean("auto_skip_credits") ? 1 : 0) != 0;
            } catch (Exception ignored) { }
            if (serverVer == null || serverVer.trim().isEmpty()) {
                try {
                    JSONObject h = new ServerApi(this).getJson("/api/health");
                    serverVer = h.optString("version", "");
                } catch (Exception ignored) { }
            }
            try {
                JSONObject em = new ServerApi(this).getJson("/api/settings/email");
                String n = em.optString("server_name", "");
                if (n != null && !n.trim().isEmpty()) serverName = n.trim();
            } catch (Exception ignored) { }
            final String fu = user, fn = serverName, fv = serverVer;
            final boolean fi = intro, fc = credits;
            ui.post(() -> {
                if (isFinishing()) return;
                userValue.setText(fu);
                serverValue.setText(PhoneSettings.serverLabel(fn, host));
                serverVersionValue.setText(PhoneSettings.serverVersionLabel(fv));
                prefsReady = false;
                skipIntro.setChecked(fi);
                skipCredits.setChecked(fc);
                prefsReady = true;
            });
        }).start();
    }

    private String versionName() {
        try {
            return getPackageManager().getPackageInfo(getPackageName(), 0).versionName;
        } catch (Exception e) {
            return BuildConfigInfo.VERSION;
        }
    }

    private int versionCode() {
        try {
            PackageInfo p = getPackageManager().getPackageInfo(getPackageName(), 0);
            if (Build.VERSION.SDK_INT >= 28) return (int) p.getLongVersionCode();
            return p.versionCode;
        } catch (Exception e) {
            return 33;
        }
    }
}
