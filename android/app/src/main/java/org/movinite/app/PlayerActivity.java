package org.movinite.app;

import android.app.Activity;
import android.app.PictureInPictureParams;
import android.content.Context;
import android.content.Intent;
import android.content.pm.ActivityInfo;
import android.content.pm.PackageManager;
import android.graphics.Bitmap;
import android.graphics.Color;
import android.net.Uri;
import android.os.Build;
import android.os.Bundle;
import android.os.Handler;
import android.os.Looper;
import android.os.SystemClock;
import android.util.Rational;
import android.view.KeyEvent;
import android.view.MotionEvent;
import android.view.GestureDetector;
import android.view.ScaleGestureDetector;
import android.view.ViewGroup;
import android.view.View;
import android.view.Window;
import android.view.WindowInsets;
import android.view.WindowInsetsController;
import android.view.WindowManager;
import android.widget.Button;
import android.widget.FrameLayout;
import android.widget.ImageButton;
import android.widget.ImageView;
import android.widget.LinearLayout;
import android.widget.ProgressBar;
import android.widget.SeekBar;
import android.widget.TextView;
import android.widget.Toast;

import androidx.media3.common.AudioAttributes;
import androidx.media3.common.C;
import androidx.media3.common.MediaItem;
import androidx.media3.common.text.Cue;
import androidx.media3.common.MimeTypes;
import androidx.media3.common.PlaybackException;
import androidx.media3.common.PlaybackParameters;
import androidx.media3.common.Player;
import androidx.media3.common.util.UnstableApi;
import androidx.media3.datasource.DefaultHttpDataSource;
import androidx.media3.datasource.HttpDataSource;
import androidx.media3.exoplayer.DefaultRenderersFactory;
import androidx.media3.exoplayer.DefaultLoadControl;
import androidx.media3.exoplayer.ExoPlayer;
import androidx.media3.exoplayer.source.DefaultMediaSourceFactory;
import androidx.media3.exoplayer.trackselection.DefaultTrackSelector;
import androidx.media3.ui.PlayerView;
import androidx.media3.ui.SubtitleView;

import org.json.JSONArray;
import org.json.JSONObject;

import java.util.ArrayList;
import java.util.Collections;
import java.util.HashMap;
import java.util.HashSet;
import java.util.List;
import java.util.Locale;
import java.util.Map;
import java.util.Set;
import java.util.concurrent.ExecutorService;
import java.util.concurrent.Executors;

/**
 * 2.4: native online player (Media3 / ExoPlayer). Browse stays in the WebView;
 * Play hands off here with the WebView login cookie applied to media requests.
 */
@UnstableApi
public class PlayerActivity extends Activity {
    static final String EXTRA_ITEM = "item_id";
    static final String EXTRA_START = "start";
    static final String EXTRA_FROM_START = "from_start";
    static final String EXTRA_AUDIO = "audio";
    static final String EXTRA_SUB = "sub";
    static final String EXTRA_ERROR = "error";
    static final String EXTRA_FALLBACK = "fallback";
    /** 2.10.0: the id of the "Play on TV" command that opened this player, so the phone can be told how it went. */
    static final String EXTRA_PLAY_ON = "play_on";
    private String playOnId;
    /** 2.10.2: this server answered full=1 with a mid-title list (older than 2.9.1); do not ask it again. */
    private boolean fullListRefused;
    /** 2.10.2: the current stream has reached READY at least once. */
    private boolean streamReady;
    /** 2.10.2: the skip button that was just pressed, so focus stays on it for the next press. */
    private View skipFocus;
    private long skipFocusAt;
    private boolean repeatingSkip;
    private boolean lastAskedFull;
    private boolean playOnBusy;

    private static final ExecutorService IO = Executors.newCachedThreadPool();
    private final Handler main = new Handler(Looper.getMainLooper());

    private ServerApi api;
    private ExoPlayer player;
    private DefaultTrackSelector tracks;
    private JSONObject caps;
    private JSONObject item;
    private JSONObject markers;
    private JSONObject me;
    private JSONObject trick;
    private final Map<Integer, Bitmap> sheets = new HashMap<>();

    private long itemId;
    private double startAt;
    private boolean fromStart;
    private final CaptionTiming timing = new CaptionTiming();
    private final StreamClock clock = new StreamClock();   // 2.8.10: title time vs the HLS window
    private int audioIdx;
    private String subKey = "";
    /** 2.9.4: the current stream was started with &burn=. */
    private boolean streamBurned;
    /** 2.9.6: text captions are fetched and drawn by the app (see CaptionCues). */
    private volatile CaptionCues captionCues;
    private String captionSource = "";      // "<item>/<key>" of the file that is loaded or loading
    private int captionGen;                 // bumps on every change so a slow fetch cannot land late
    private String captionShown = "";
    private String mode = "";
    private final Set<String> triedModes = new HashSet<>();
    private int shareWaits;          // 2.9.10: 503 "share not answering" retries used for this title
    private boolean lanDropped;      // 2.9.10: the LAN address failed once; stay on the saved address
    private boolean triedDirect;
    private boolean autoSkipIntro, autoSkipCredits;
    private boolean skippedIntro, shownUpNext, cancelledUpNext, skippedCredits;
    /** 2.10.9: title time before / target of a seek that has not produced a picture yet; -1 when none. */
    private long seekFromMs = -1, seekToMs = -1;
    private boolean seekRetried;
    private int upNextLeft;
    private boolean chromeOn = true;
    private boolean seeking;
    private boolean ended;

    private PlayerView surface;
    private SubtitleView subtitleView;
    private int navInsetBottom;
    private int captionMinBottom;
    private View chrome, wait, skipRow, upNext, menu, captionsMenu, btnPlay;
    private TextView title, modeLab, titleMeta, qualityBadge, waitText, debugLine, tCur, tEnd, upTitle, upCount, menuTitle, captionsMenuTitle;
    private SeekBar seek;
    private ImageView trickView;
    // Phone 2.8.5 uses ImageButtons for ±10s; television still uses Buttons. Bind as View.
    private View btnBack10, btnFwd10;
    private Button btnAudio, btnSubs, btnQuality;
    private Button btnIntro, btnCredits, btnPlayNow, btnCancel;
    private LinearLayout menuList, captionsMenuList;
    private View transport, skipCueBack, skipCueFwd;
    private TextView skipCueBackText, skipCueFwdText;
    private float speed = 1f;
    private final SkipCue skipCue = new SkipCue();
    private int insetL, insetT, insetR, insetB;
    private int chromePadL, chromePadT, chromePadR, chromePadB;
    /** 0 none, 1 settings sheet, 2 captions picker (so Back returns to the right place). */
    private int menuKind;
    /** 2.9.6: the row to focus when a sheet is rebuilt (so repeated timing presses stay put). */
    private String menuFocusKey;

    private final Runnable hideChrome = () -> { if (chromeOn && !seeking && !menuOpen()) setChrome(false); };
    private GestureDetector gestures;
    private ScaleGestureDetector pincher;
    private boolean pinchHandled;
    private boolean fillCrop;
    private int stalls;
    private long stallStartedAt;
    private double stallS;
    private long playStartedAt;

    private final Runnable tick = new Runnable() {
        @Override public void run() {
            syncChrome();
            if (player != null && itemId != 0 && isTelevision())
                PlayOnListener.now = new PlayOn.Now(itemId, titleNowS(), !player.getPlayWhenReady());
            main.postDelayed(this, 250);
        }
    };
    private final Runnable captionTick = new Runnable() {
        @Override public void run() {
            drawCaption();
            main.postDelayed(this, 50);
        }
    };
    private final Runnable save = new Runnable() {
        @Override public void run() {
            saveProgress(false);
            main.postDelayed(this, 10000);
        }
    };
    private final Runnable upTick = new Runnable() {
        @Override public void run() {
            if (upNext.getVisibility() != View.VISIBLE) return;
            upNextLeft--;
            if (upNextLeft <= 0) { playNext(); return; }
            upCount.setText("Playing in " + upNextLeft + "s");
            main.postDelayed(this, 1000);
        }
    };

    /** Called from the JS bridge on the UI thread. Returns a JSON status string. */
    static String startFromJs(Context c, String json) {
        try {
            JSONObject o = new JSONObject(json == null ? "{}" : json);
            long id = o.getLong("item_id");
            if (id == 0) return "{\"ok\":false,\"detail\":\"no item\"}";
            if (Prefs.serverUrl(c) == null) return "{\"ok\":false,\"detail\":\"no server\"}";
            double start = o.optDouble("start", 0);
            // 2.9.2: Play from start sends start=0. Resume already puts the saved time in start.
            // Default from_start when start is 0 so this works even if the web UI is still on 2.8.1.
            boolean fromStart = o.optBoolean("from_start", start <= 0);
            Intent i = new Intent(c, PlayerActivity.class)
                .putExtra(EXTRA_ITEM, id)
                .putExtra(EXTRA_START, start)
                .putExtra(EXTRA_FROM_START, fromStart)
                .putExtra(EXTRA_AUDIO, o.optInt("audio", 0))
                .putExtra(EXTRA_SUB, o.optString("sub", ""));
            if (c instanceof MainActivity) {
                ((MainActivity) c).startActivityForResult(i, MainActivity.REQ_NATIVE_PLAY);
            } else if (c instanceof Activity) {
                ((Activity) c).startActivityForResult(i, MainActivity.REQ_NATIVE_PLAY);
            } else {
                i.addFlags(Intent.FLAG_ACTIVITY_NEW_TASK);
                c.startActivity(i);
            }
            return "{\"ok\":true}";
        } catch (Exception e) {
            return "{\"ok\":false}";
        }
    }

    @Override
    protected void onCreate(Bundle b) {
        super.onCreate(b);
        api = new ServerApi(this);
        caps = Caps.detect(this);
        itemId = getIntent().getLongExtra(EXTRA_ITEM, 0);
        startAt = getIntent().getDoubleExtra(EXTRA_START, 0);
        fromStart = getIntent().getBooleanExtra(EXTRA_FROM_START, false);
        audioIdx = getIntent().getIntExtra(EXTRA_AUDIO, 0);
        subKey = getIntent().getStringExtra(EXTRA_SUB);
        playOnId = getIntent().getStringExtra(EXTRA_PLAY_ON);
        subKey = CaptionSwitch.normalizeKey(subKey);
        if (itemId == 0 || !api.signedIn()) {
            Toast.makeText(this, itemId == 0 ? "Nothing to play" : "Your session has ended. Please sign in again.", Toast.LENGTH_LONG).show();
            finish();
            return;
        }
        getWindow().addFlags(WindowManager.LayoutParams.FLAG_KEEP_SCREEN_ON);
        if (Build.VERSION.SDK_INT >= 26) {
            try { getWindow().setColorMode(ActivityInfo.COLOR_MODE_HDR); } catch (Exception ignored) { }
        }
        setRequestedOrientation(ActivityInfo.SCREEN_ORIENTATION_SENSOR_LANDSCAPE);
        applyCutoutAndEdgeToEdge();
        setContentView(R.layout.activity_player);
        bind();
        immersive();
        buildPlayer();
        IO.execute(this::loadAndPlay);
    }

    private void bind() {
        surface = findViewById(R.id.surface);
        subtitleView = findViewById(R.id.subtitles);
        CaptionLooks.apply(subtitleView);
        captionMinBottom = (int) (16 * getResources().getDisplayMetrics().density);
        if (surface != null && surface.getSubtitleView() != null)
            surface.getSubtitleView().setVisibility(View.GONE);
        View root = findViewById(R.id.root);
        if (root != null) {
            root.setOnApplyWindowInsetsListener((v, insets) -> {
                int l = insets.getSystemWindowInsetLeft();
                int top = insets.getSystemWindowInsetTop();
                int r = insets.getSystemWindowInsetRight();
                int bottom = insets.getSystemWindowInsetBottom();
                if (Build.VERSION.SDK_INT >= 28 && insets.getDisplayCutout() != null) {
                    android.view.DisplayCutout cut = insets.getDisplayCutout();
                    l = Math.max(l, cut.getSafeInsetLeft());
                    top = Math.max(top, cut.getSafeInsetTop());
                    r = Math.max(r, cut.getSafeInsetRight());
                    bottom = Math.max(bottom, cut.getSafeInsetBottom());
                }
                if (Build.VERSION.SDK_INT >= 30) {
                    android.graphics.Insets bars = insets.getInsets(
                        WindowInsets.Type.systemBars() | WindowInsets.Type.displayCutout());
                    l = Math.max(l, bars.left);
                    top = Math.max(top, bars.top);
                    r = Math.max(r, bars.right);
                    bottom = Math.max(bottom, bars.bottom);
                }
                insetL = l; insetT = top; insetR = r; insetB = bottom;
                navInsetBottom = bottom;
                applyChromeInsets();
                applyCaptionPadding();
                constrainOpenSheets();
                return insets;
            });
            root.requestApplyInsets();
        }
        chrome = findViewById(R.id.chrome);
        if (chrome != null) {
            chromePadL = chrome.getPaddingLeft();
            chromePadT = chrome.getPaddingTop();
            chromePadR = chrome.getPaddingRight();
            chromePadB = chrome.getPaddingBottom();
        }
        transport = findViewById(R.id.transport);
        skipCueBack = findViewById(R.id.skip_cue_back);
        skipCueFwd = findViewById(R.id.skip_cue_fwd);
        skipCueBackText = findViewById(R.id.skip_cue_back_text);
        skipCueFwdText = findViewById(R.id.skip_cue_fwd_text);
        wait = findViewById(R.id.wait);
        waitText = findViewById(R.id.wait_text);
        debugLine = findViewById(R.id.debug);
        skipRow = findViewById(R.id.skip_row);
        upNext = findViewById(R.id.upnext);
        menu = findViewById(R.id.menu);
        title = findViewById(R.id.title);
        modeLab = findViewById(R.id.mode);
        titleMeta = findViewById(R.id.title_meta);
        qualityBadge = findViewById(R.id.quality_badge);
        tCur = findViewById(R.id.t_cur);
        tEnd = findViewById(R.id.t_end);
        seek = findViewById(R.id.seek);
        trickView = findViewById(R.id.trick);
        btnPlay = findViewById(R.id.btn_play);
        btnBack10 = findViewById(R.id.btn_back10);
        btnFwd10 = findViewById(R.id.btn_fwd10);
        btnAudio = findViewById(R.id.btn_audio);
        btnSubs = findViewById(R.id.btn_subs);
        btnQuality = findViewById(R.id.btn_quality);
        btnIntro = findViewById(R.id.btn_intro);
        btnCredits = findViewById(R.id.btn_credits);
        btnPlayNow = findViewById(R.id.btn_playnow);
        btnCancel = findViewById(R.id.btn_cancel);
        upTitle = findViewById(R.id.upnext_title);
        upCount = findViewById(R.id.upnext_count);
        menuTitle = findViewById(R.id.menu_title);
        menuList = findViewById(R.id.menu_list);
        captionsMenu = findViewById(R.id.captions_menu);
        captionsMenuTitle = findViewById(R.id.captions_menu_title);
        captionsMenuList = findViewById(R.id.captions_menu_list);

        if (btnPlay != null) btnPlay.setOnClickListener(v -> togglePlay());
        if (btnBack10 != null) btnBack10.setOnClickListener(v -> seekBy(SkipControls.LEFT_MS));
        if (btnFwd10 != null) btnFwd10.setOnClickListener(v -> seekBy(SkipControls.RIGHT_MS));
        if (btnAudio != null) btnAudio.setOnClickListener(v -> openAudioMenu());
        if (btnSubs != null) btnSubs.setOnClickListener(v -> openSubMenu());
        if (btnQuality != null) btnQuality.setOnClickListener(v -> openQualityMenu());
        if (btnIntro != null) btnIntro.setOnClickListener(v -> skipIntro());
        if (btnCredits != null) btnCredits.setOnClickListener(v -> skipCredits());
        if (btnPlayNow != null) btnPlayNow.setOnClickListener(v -> playNext());
        if (btnCancel != null) btnCancel.setOnClickListener(v -> cancelUpNext());
        View back = findViewById(R.id.btn_back);
        if (back != null) back.setOnClickListener(v -> finish());
        View playOn = findViewById(R.id.btn_playon);
        if (playOn != null) playOn.setOnClickListener(v -> {
            if (menuKind == MENU_PLAY_ON && menuOpen()) hideMenu();
            else openPlayOn();
        });
        View pip = findViewById(R.id.btn_pip);
        if (pip != null) pip.setOnClickListener(v -> enterPip(true));
        View captions = findViewById(R.id.btn_captions);
        if (captions != null) captions.setOnClickListener(v -> {
            if (menuKind == MENU_CAPTIONS && menuOpen()) hideMenu();
            else openCaptionPicker();
        });
        // 2.9.8: a Quality button beside CC opens the Quality list directly.
        View quality = findViewById(R.id.btn_quality_icon);
        if (quality != null) quality.setOnClickListener(v -> {
            if (menuKind == MENU_QUALITY && menuOpen()) hideMenu();
            else { menuKind = MENU_QUALITY; openQualityMenu(); }
        });
        View gear = findViewById(R.id.btn_gear);
        if (gear != null) gear.setOnClickListener(v -> {
            if (menuKind == MENU_SETTINGS && menuOpen()) hideMenu();
            else openSettingsMenu();
        });
        speed = Prefs.playbackSpeed(this);
        seek.setOnSeekBarChangeListener(new SeekBar.OnSeekBarChangeListener() {
            @Override public void onProgressChanged(SeekBar s, int p, boolean fromUser) {
                if (!fromUser || player == null) return;
                long dur = titleDurMs();
                long pos = dur <= 0 ? 0 : dur * p / 1000;
                tCur.setText(fmt(pos));
                showTrick(pos / 1000.0);
            }
            @Override public void onStartTrackingTouch(SeekBar s) {
                seeking = true;
                setSeekDragging(true);
                showChrome();
            }
            @Override public void onStopTrackingTouch(SeekBar s) {
                seeking = false;
                setSeekDragging(false);
                if (player != null) {
                    long dur = titleDurMs();
                    seekToTitle(dur <= 0 ? 0 : dur * s.getProgress() / 1000);
                }
                trickView.setVisibility(View.GONE);
                bumpChrome();
            }
        });
        seek.setOnFocusChangeListener((v, has) -> {
            if (has) showChrome();
            setSeekDragging(has || seeking);
        });
        setChrome(true);
        bindTouch();
        View close = findViewById(R.id.btn_close);
        if (close != null) close.setOnClickListener(v -> finish());
        View fit = findViewById(R.id.btn_fit);
        if (fit != null) fit.setOnClickListener(v -> {
            String msg = fillCrop ? "Fit" : "Fill";
            applyFitFill(!fillCrop, msg);
            Toast.makeText(this, msg, Toast.LENGTH_SHORT).show();
        });
    }

    /** 2.4.4: tap empty video to show/hide controls; double-tap sides seek ±10s; pinch toggles fit/fill. */
    private void bindTouch() {
        View root = findViewById(R.id.root);
        gestures = new GestureDetector(this, new GestureDetector.SimpleOnGestureListener() {
            @Override public boolean onDown(MotionEvent e) { return true; }
            @Override public boolean onSingleTapConfirmed(MotionEvent e) {
                if (hitInteractive(e)) return false;
                if (menuOpen()) { hideMenu(); return true; }
                if (chromeOn) setChrome(false);
                else showChrome();
                return true;
            }
            @Override public boolean onDoubleTap(MotionEvent e) {
                if (hitInteractive(e)) return false;
                int w = surface != null ? surface.getWidth() : findViewById(R.id.root) != null
                    ? findViewById(R.id.root).getWidth() : 0;
                int a = NativePlay.doubleTapAction(e.getX(), w);
                if (a == NativePlay.TAP_BACK) seekBy(SkipControls.LEFT_MS, true);
                else if (a == NativePlay.TAP_FWD) seekBy(SkipControls.RIGHT_MS, true);
                else if (menuOpen()) hideMenu();
                else {
                    if (chromeOn) setChrome(false); else showChrome();
                }
                return true;
            }
        });
        pincher = new ScaleGestureDetector(this, new ScaleGestureDetector.SimpleOnScaleGestureListener() {
            @Override public void onScaleEnd(ScaleGestureDetector d) {
                NativePlay.Pinch r = NativePlay.pinch(d.getScaleFactor(), fillCrop, videoAlreadyFills());
                if (r.message != null)
                    Toast.makeText(PlayerActivity.this, r.message, Toast.LENGTH_SHORT).show();
                if (r.apply) applyFitFill(r.fillCrop, r.message);
                pinchHandled = true;
            }
        });
        if (root != null) {
            root.setClickable(true);
            // 2.9.6: a clickable view is focusable by default on Android 8+. The full-screen root then
            // took D-pad focus and nothing is "below" or "beside" it, so the remote could not reach
            // CC, the gear or the seek bar, and OK did nothing while paused.
            root.setFocusable(false);
        }
    }

    private boolean hitInteractive(MotionEvent e) {
        View root = findViewById(R.id.root);
        if (root == null) return false;
        View v = hit(root, e.getRawX(), e.getRawY());
        while (v != null) {
            int id = v.getId();
            if (v instanceof Button || v instanceof ImageButton || v instanceof SeekBar) return true;
            if (id == R.id.menu || id == R.id.captions_menu || id == R.id.upnext || id == R.id.skip_row) return true;
            if (id == R.id.btn_play || id == R.id.btn_captions || id == R.id.btn_gear || id == R.id.btn_quality_icon
                || id == R.id.btn_pip || id == R.id.btn_playon || id == R.id.btn_back || id == R.id.btn_close
                || id == R.id.btn_back10 || id == R.id.btn_fwd10 || id == R.id.transport) return true;
            if (!(v.getParent() instanceof View)) break;
            v = (View) v.getParent();
        }
        return false;
    }

    private static View hit(View v, float rawX, float rawY) {
        int[] loc = new int[2];
        v.getLocationOnScreen(loc);
        if (rawX < loc[0] || rawY < loc[1] || rawX >= loc[0] + v.getWidth() || rawY >= loc[1] + v.getHeight())
            return null;
        if (v instanceof ViewGroup) {
            ViewGroup g = (ViewGroup) v;
            for (int i = g.getChildCount() - 1; i >= 0; i--) {
                View child = g.getChildAt(i);
                if (child.getVisibility() != View.VISIBLE) continue;
                View found = hit(child, rawX, rawY);
                if (found != null) return found;
            }
        }
        return v;
    }

    private void toggleFitFill() {
        applyFitFill(!fillCrop, fillCrop ? "Fit" : "Fill");
    }

    private void applyFitFill(boolean fill, String message) {
        if (fill && subBurns() && !PlaybackStart.allowFillWhenBurnedIn()) {
            fillCrop = false;
            if (surface != null)
                surface.setResizeMode(androidx.media3.ui.AspectRatioFrameLayout.RESIZE_MODE_FIT);
            View fit = findViewById(R.id.btn_fit);
            if (fit instanceof Button) ((Button) fit).setText("Fill");
            Toast.makeText(this, PlaybackStart.fillWithBurnInMessage(), Toast.LENGTH_LONG).show();
            showChrome();
            applyCaptionPadding();
            return;
        }
        fillCrop = fill;
        if (surface != null)
            surface.setResizeMode(fillCrop ? androidx.media3.ui.AspectRatioFrameLayout.RESIZE_MODE_ZOOM
                : androidx.media3.ui.AspectRatioFrameLayout.RESIZE_MODE_FIT);
        View fit = findViewById(R.id.btn_fit);
        if (fit instanceof Button) ((Button) fit).setText(fillCrop ? "Fit" : "Fill");
        showChrome();
        applyCaptionPadding();
    }

    private void applyCaptionPadding() {
        if (subtitleView == null) return;
        int chromeH = 0;
        if (chromeOn) {
            View row = findViewById(R.id.seek);
            if (row != null) {
                View parent = row.getParent() instanceof View ? (View) row.getParent() : row;
                chromeH = parent.getHeight();
            }
            if (chromeH <= 0) chromeH = (int) (120 * getResources().getDisplayMetrics().density);
        }
        int bottom = PlaybackStart.captionBottomPx(navInsetBottom, chromeH, chromeOn, captionMinBottom);
        subtitleView.setPadding(subtitleView.getPaddingLeft(), subtitleView.getPaddingTop(),
            subtitleView.getPaddingRight(), bottom);
    }

    private boolean videoAlreadyFills() {
        if (player == null || surface == null) return false;
        try {
            androidx.media3.common.VideoSize v = player.getVideoSize();
            return NativePlay.alreadyFills(v.width, v.height, surface.getWidth(), surface.getHeight());
        } catch (Exception e) {
            return false;
        }
    }

    private void buildPlayer() {
        Map<String, String> headers = new HashMap<>();
        String cookie = api.cookieHeader();
        if (cookie != null) headers.put("Cookie", cookie);
        headers.put("User-Agent", "Movinite-Android/" + BuildConfigInfo.VERSION);
        DefaultHttpDataSource.Factory http = new DefaultHttpDataSource.Factory()
            .setAllowCrossProtocolRedirects(true)
            .setConnectTimeoutMs(15_000)
            .setReadTimeoutMs(30_000)
            .setDefaultRequestProperties(headers);
        DefaultRenderersFactory rf = new DefaultRenderersFactory(this).setEnableDecoderFallback(true);
        tracks = new DefaultTrackSelector(this);
        // 2.9.1: don't auto-select a sidecar with no language (the Joker YTS file was shown by default).
        tracks.setParameters(tracks.buildUponParameters().setSelectUndeterminedTextLanguage(false));
        DefaultLoadControl load = new DefaultLoadControl.Builder()
            .setBufferDurationsMs(5_000, 30_000, 2_000, 5_000)
            .build();
        player = new ExoPlayer.Builder(this)
            .setRenderersFactory(rf)
            .setTrackSelector(tracks)
            .setLoadControl(load)
            .setMediaSourceFactory(new DefaultMediaSourceFactory(http))
            .setSeekBackIncrementMs(10_000)
            .setSeekForwardIncrementMs(10_000)
            .build();
        player.setAudioAttributes(new AudioAttributes.Builder()
            .setUsage(C.USAGE_MEDIA)
            .setContentType(C.AUDIO_CONTENT_TYPE_MOVIE)
            .build(), true);
        player.setHandleAudioBecomingNoisy(true);
        surface.setPlayer(player);
        player.addListener(new Player.Listener() {
            @Override public void onPlaybackStateChanged(int st) {
                if (st == Player.STATE_BUFFERING && player.getCurrentPosition() > 500) {
                    stalls++;
                    if (stallStartedAt == 0) stallStartedAt = System.currentTimeMillis();
                }
                if (st == Player.STATE_READY) {
                    shareWaits = 0;   // 2.9.10: it played, so a later share stall gets its full set of retries
                    seekFromMs = -1; seekToMs = -1; seekRetried = false;   // 2.10.9: the seek (if any) arrived
                    ackPlayOn(true, "");
                    setWait(false, null);
                    if (playStartedAt == 0) playStartedAt = System.currentTimeMillis();
                    if (stallStartedAt > 0) {
                        stallS += Math.max(0, (System.currentTimeMillis() - stallStartedAt) / 1000.0);
                        stallStartedAt = 0;
                    }
                    showDebug("");   // 2.10.2: an error line from an earlier failure must not stay under later spinners
                    clock.calibrate(itemDurMs(), player.getDuration() > 0 ? player.getDuration() : 0);
                    if (!streamReady && clock.fullRefused()) {
                        // An older server listed the stream from the playhead: the start position that
                        // was set for a full list is wrong in this window. Go to the right place.
                        fullListRefused = true;
                        if (startAt > 1) player.seekTo(clock.toPlayerMs((long) (startAt * 1000)));
                    }
                    streamReady = true;
                    if (PlaybackStart.shouldSeekOnReady(!"direct".equals(mode), startAt, player.getCurrentPosition() / 1000.0))
                        player.seekTo((long) (startAt * 1000));
                    startAt = 0;
                }
                if (st == Player.STATE_ENDED && !streamReady && lastAskedFull && !fullListRefused && startAt > 1) {
                    // 2.10.2: a full-list start position lay past the end of a mid-title list from an
                    // older server. That is not the end of the film: open the stream the old way.
                    fullListRefused = true;
                    startStream(mode, startAt);
                    return;
                }
                if (st == Player.STATE_ENDED) { ended = true; saveProgress(true); showUpNext(true); }
                syncChrome();
            }
            @Override public void onIsPlayingChanged(boolean n) { syncChrome(); bumpChrome(); }
            @Override public void onPlayerError(PlaybackException e) {
                main.post(() -> onPlayError(e));
            }
        });
    }

    private void loadAndPlay() {
        try {
            // 2.9.10: on the server's own network, fetch the film from its LAN address.
            if (!lanDropped && !api.onLan()) api.tryLan();
            String q = Caps.asQuery(caps);
            try {
                item = api.getJson("/api/items/" + itemId + "?" + q);
            } catch (Exception e) {
                if (!api.onLan()) throw e;
                api.useHome();
                lanDropped = true;
                item = api.getJson("/api/items/" + itemId + "?" + q);
            }
            try { markers = api.getJson("/api/items/" + itemId + "/markers"); } catch (Exception e) { markers = new JSONObject(); }
            try { me = api.getJson("/api/me"); } catch (Exception e) { me = new JSONObject(); }
            autoSkipIntro = me.optBoolean("auto_skip_intro", false);
            autoSkipCredits = me.optBoolean("auto_skip_credits", false);
            startAt = PlaybackStart.resolveStart(fromStart, startAt, item.optDouble("position", 0));
            try {
                trick = api.getJson("/api/items/" + itemId + "/trickplay");
                if (trick != null && "ready".equals(trick.optString("status")) || "partial".equals(trick.optString("status")))
                    prefetchSheets();
            } catch (Exception ignored) { }
            final String first = pickMode(false);
            main.post(() -> {
                applyTitle();
                startStream(first, startAt);
            });
        } catch (Exception e) {
            main.post(() -> {
                Toast.makeText(this, e.getMessage() == null ? "Couldn't start playback" : e.getMessage(), Toast.LENGTH_LONG).show();
                finish();
            });
        }
    }

    private void applyTitle() {
        if (item == null) return;
        if (title != null) title.setText(PlayerChrome.displayTitle(item));
        if (titleMeta != null) {
            String meta = PlayerChrome.metaLine(item.optInt("year"), item.optDouble("duration", 0));
            titleMeta.setText(meta);
            titleMeta.setVisibility(meta.isEmpty() ? View.GONE : View.VISIBLE);
        }
    }

    private JSONObject pb() { return item == null ? new JSONObject() : item.optJSONObject("playback"); }

    private boolean subBurns() {
        JSONObject p = pb();
        if (p == null || subKey.isEmpty()) return false;
        JSONArray subs = p.optJSONArray("subtitles");
        for (int i = 0; subs != null && i < subs.length(); i++) {
            JSONObject s = subs.optJSONObject(i);
            if (s != null && subKey.equals(s.optString("key")) && (s.optBoolean("burn") || "image".equals(s.optString("kind"))))
                return true;
        }
        return false;
    }

    private String pickMode(boolean afterFail) {
        JSONObject p = pb();
        if (p == null) return "1080p";
        if (subBurns()) return firstTranscode(p);
        if (!afterFail && (p.optBoolean("direct") || p.optBoolean("direct_maybe"))) return "direct";
        if (p.optBoolean("remux")) return "remux";
        return firstTranscode(p);
    }

    private String firstTranscode(JSONObject p) {
        JSONArray hi = p.optJSONArray("hires");
        if (hi != null && hi.length() > 0) {
            String h = PlayFallback.preferredHires(hi, caps.optBoolean("soft", false));
            return caps.optBoolean("hevc") ? h + ".hevc" : h;
        }
        JSONArray pr = p.optJSONArray("profiles");
        if (pr != null && pr.length() > 0) return pr.optString(0);
        return "1080p";
    }

    private void startStream(String m, double at) {
        if (player == null || item == null) return;
        if (!QualityMenu.validMode(m)) m = pickMode(false);   // 2.8.9: never build a stream URL from a null or odd mode
        mode = m;
        if (m != null) triedModes.add(m);
        ended = false;
        shownUpNext = false;
        seekFromMs = -1; seekToMs = -1;
        long seekMs = (long) Math.max(0, at * 1000);
        setWait(true, label(m));
        if (modeLab != null) modeLab.setText(label(m));
        applyQualityBadge(m);
        if (player != null) player.setPlaybackParameters(new PlaybackParameters(speed));
        MediaItem.Builder b = new MediaItem.Builder();
        if ("direct".equals(m)) {
            clock.startDirect();
            lastAskedFull = false;
            triedDirect = true;
            streamBurned = false;
            b.setUri(api.base + "/api/items/" + itemId + "/file");
        } else {
            int seg = pb() != null ? pb().optInt("seg", 2) : 2;
            int startSeg = PlaybackStart.startSegment(at, seg);
            // 2.10.2: ask for the whole title's list so a skip back is a seek inside this stream. Until
            // now the list began at the playhead and every skip back before it opened a new stream
            // (spinner and a new decoder for each -10s). Shared titles keep the old list.
            boolean remote = pb() != null && pb().optBoolean("remote");
            boolean full = PlaybackStart.askFullList(itemId, remote, fullListRefused);
            if (full) clock.startHlsFull(); else clock.startHls(at, seg);
            lastAskedFull = full;
            String burn = "";
            int burnIdx = subBurns() ? CaptionSwitch.burnIndex(subKey) : 0;
            if (burnIdx > 0) burn = "&burn=" + burnIdx;
            streamBurned = burnIdx > 0;
            String url = api.base + "/api/items/" + itemId + "/hls/" + m + "/index.m3u8?audio=" + audioIdx
                + "&" + Caps.asQuery(caps) + "&player=" + Uri.encode(PlaybackStart.playerToken(BuildConfigInfo.VERSION, fromStart))
                + PlaybackStart.hlsStartQuery(startSeg, fromStart) + (full ? "&full=1" : "") + burn;
            b.setUri(url).setMimeType(MimeTypes.APPLICATION_M3U8);
        }
        // 2.9.3: release the current decoder before opening a new item. Replacing a mid-title
        // 4K direct-play stream in place (the old captions-Off path) crashed the phone player.
        if (player.getMediaItemCount() > 0) {
            player.stop();
            player.clearMediaItems();
        }
        streamReady = false;
        // A full list must be opened at the position, never at 0: the server would take a request for
        // the first segment as a real seek back to the opening.
        if (lastAskedFull && seekMs > 1000)
            player.setMediaItem(b.build(), seekMs);
        else
            player.setMediaItem(b.build());
        applyTextTrack();
        player.prepare();
        if (seekMs > 1000 && "direct".equals(m)) player.seekTo(seekMs);
        player.play();
        bumpChrome();
    }

    // ---- 2.9.6: text captions ----

    /** Load (or drop) the caption file for the current choice. Safe to call again and again. */
    private void syncCaptionSource(boolean reload) {
        boolean text = subKey != null && !subKey.isEmpty() && !subBurns();
        String want = text ? itemId + "/" + subKey : "";
        if (!reload && want.equals(captionSource)) return;
        captionSource = want;
        final int gen = ++captionGen;
        captionCues = null;
        showCaption("");
        if (!text) return;
        final long id = itemId;
        final String key = subKey;
        IO.execute(() -> fetchCaptions(id, key, gen));
    }

    /**
     * The server answers 202 with an empty file while it is still extracting an embedded track.
     * Keep asking (it says how long to wait) instead of showing nothing for the whole session.
     */
    private void fetchCaptions(long id, String key, int gen) {
        String path = "/api/items/" + id + "/subs/" + key + ".vtt";
        boolean told = false;
        try {
            for (int tries = 0; tries < 100; tries++) {
                if (gen != captionGen) return;
                ServerApi.Vtt v = api.getVtt(path);
                if (!v.pending()) {
                    final CaptionCues cues = CaptionCues.parse(v.body);
                    main.post(() -> {
                        if (gen != captionGen) return;
                        captionCues = cues;
                        if (cues.isEmpty())
                            Toast.makeText(this, "This subtitle track has no text", Toast.LENGTH_LONG).show();
                        drawCaption();
                    });
                    return;
                }
                if (!told) {
                    told = true;
                    main.post(() -> {
                        if (gen == captionGen)
                            Toast.makeText(this, "Preparing subtitles\u2026 they will appear in a moment", Toast.LENGTH_LONG).show();
                    });
                }
                Thread.sleep(v.retryAfterS * 1000L);
            }
            throw new Exception("still preparing");
        } catch (Exception e) {
            main.post(() -> {
                if (gen != captionGen) return;
                captionSource = "";      // so picking the track again retries
                Toast.makeText(this, "Couldn't load these subtitles. Pick the track again to retry.", Toast.LENGTH_LONG).show();
            });
        }
    }

    /** Draw the cue for the current title time. A positive delay shows captions later. */
    private void drawCaption() {
        CaptionCues cues = captionCues;
        if (cues == null || player == null || subKey == null || subKey.isEmpty()) { showCaption(""); return; }
        showCaption(cues.textAt(clock.absMs(player.getCurrentPosition()) - timing.delayMs()));
    }

    private void showCaption(String text) {
        if (subtitleView == null) return;
        if (text == null) text = "";
        if (text.equals(captionShown)) return;
        captionShown = text;
        if (text.isEmpty()) subtitleView.setCues(Collections.emptyList());
        else subtitleView.setCues(Collections.singletonList(new Cue.Builder().setText(text).build()));
    }

    private String describeError(PlaybackException e) {
        Integer http = null;
        String cause = null;
        Throwable c = e == null ? null : e.getCause();
        while (c != null) {
            if (c instanceof HttpDataSource.InvalidResponseCodeException)
                http = ((HttpDataSource.InvalidResponseCodeException) c).responseCode;
            if (cause == null && c.getMessage() != null) cause = c.getMessage();
            c = c.getCause();
        }
        return PlayFallback.errorDetail(e == null ? null : e.getErrorCodeName(),
            http, e == null ? null : e.getMessage(), cause);
    }

    private void showDebug(String s) {
        if (debugLine == null) return;
        debugLine.setText(s == null ? "" : s);
        debugLine.setVisibility(s == null || s.isEmpty() ? View.GONE : View.VISIBLE);
    }

    private void onPlayError(PlaybackException e) {
        String detail = describeError(e);
        showDebug(detail);
        HttpDataSource.InvalidResponseCodeException bad = null;
        for (Throwable c = e == null ? null : e.getCause(); c != null && bad == null; c = c.getCause())
            if (c instanceof HttpDataSource.InvalidResponseCodeException) bad = (HttpDataSource.InvalidResponseCodeException) c;
        // 2.9.10: the share holding this title is not answering. Say so and try the same stream
        // again after the time the server gives, rather than stepping down through the qualities.
        if (bad != null && ShareWait.applies(bad.responseCode) && shareWaits < ShareWait.MAX_TRIES && mode != null) {
            shareWaits++;
            final int waitS = ShareWait.retryAfterS(bad.headerFields);
            final String again = mode;
            final double at = titleNowS();
            setWait(true, ShareWait.message(ShareWait.detail(bad.responseBody), waitS, shareWaits));
            main.postDelayed(() -> { if (!isFinishing()) startStream(again, at); }, waitS * 1000L);
            return;
        }
        // 2.10.9: the stream failed on a seek (MS-117: the server refused the init segment). Open a new
        // stream once at the same quality rather than stepping down. It opens at the seek target, or at
        // the place the viewer came from when the target is the very end of the title.
        if (seekFromMs >= 0 && !seekRetried && mode != null) {
            final double at = SeekRecovery.reopenAtS(seekFromMs, seekToMs, titleDurMs());
            seekFromMs = -1; seekToMs = -1; seekRetried = true;
            startAt = at;
            startStream(mode, at);
            return;
        }
        // 2.9.10: a failure while using the LAN address goes back to the saved address once,
        // at the same quality, before any fallback.
        if (bad == null && api.onLan() && !lanDropped && mode != null) {
            lanDropped = true;
            api.useHome();
            startStream(mode, titleNowS());
            return;
        }
        if (waitText != null) waitText.setText(detail);
        if (mode != null) triedModes.add(mode);
        String next = PlayFallback.nextMode(mode, pb(), caps, triedModes);
        if (next != null && !PlayFallback.WEB.equals(next)) {
            Toast.makeText(this, "Switching to " + label(next) + " \u00b7 " + detail, Toast.LENGTH_SHORT).show();
            startAt = titleNowS();
            startStream(next, startAt);
            return;
        }
        // 2.4.3: after HEVC and H.264 fail, hand the title back to the in-page player.
        handBackToWeb(detail, true);
    }

    /** Finish this activity and let MainActivity resume the title in the in-page player. */
    private void handBackToWeb(String detail, boolean reportError) {
        if (reportError) sendPlayReport(detail, true);
        ackPlayOn(false, detail == null || detail.isEmpty() ? "The TV could not play it" : detail);
        String msg = (detail == null || detail.isEmpty())
            ? "Opening the in-page player"
            : "Opening the in-page player \u00b7 " + detail;
        Intent data = new Intent()
            .putExtra(EXTRA_ITEM, itemId)
            .putExtra(EXTRA_START, titleNowS())
            .putExtra(EXTRA_AUDIO, audioIdx)
            .putExtra(EXTRA_SUB, subKey == null ? "" : subKey)
            .putExtra(EXTRA_ERROR, reportError && detail != null ? detail : "")
            .putExtra(EXTRA_FALLBACK, PlayFallback.WEB);
        setResult(RESULT_OK, data);
        Toast.makeText(this, msg, Toast.LENGTH_LONG).show();
        finish();
    }

    /**
     * 2.9.6: ExoPlayer's own text renderer stays off (it would draw a direct-play file's embedded
     * track on top of ours). The chosen text track is loaded and drawn by the app.
     */
    private void applyTextTrack() {
        if (tracks != null) {
            tracks.setParameters(tracks.buildUponParameters()
                .setRendererDisabled(C.TRACK_TYPE_TEXT, true)
                .setTrackTypeDisabled(C.TRACK_TYPE_TEXT, true));
        }
        syncCaptionSource(false);
    }

    private String label(String m) {
        return QualityMenu.label(m);
    }

    // ---- chrome / remote ----
    private boolean menuOpen() {
        return (menu != null && menu.getVisibility() == View.VISIBLE)
            || (captionsMenu != null && captionsMenu.getVisibility() == View.VISIBLE);
    }

    private void setChrome(boolean on) {
        chromeOn = on;
        if (chrome != null) chrome.setVisibility(on ? View.VISIBLE : View.INVISIBLE);
        applyPlayButtonVisibility();
        applySkipPadding();
        applyCaptionPadding();
        if (on) {
            boolean introOn = btnIntro != null && btnIntro.getVisibility() == View.VISIBLE;
            boolean creditsOn = btnCredits != null && btnCredits.getVisibility() == View.VISIBLE;
            boolean nextOn = upNext != null && upNext.getVisibility() == View.VISIBLE;
            // 2.10.2: a skip button that has focus keeps it. Showing the controls after -10s used to move
            // focus to Play, so a second -10s needed Left again and OK paused the film instead.
            boolean onSkip = (btnBack10 != null && btnBack10.isFocused()) || (btnFwd10 != null && btnFwd10.isFocused());
            if (btnPlay != null && !btnPlay.isFocused() && (seek == null || !seek.isFocused()) && !menuOpen()
                && !introOn && !creditsOn && !nextOn && !onSkip)
                btnPlay.requestFocus();
            bumpChrome();
        } else {
            main.removeCallbacks(hideChrome);
            if (trickView != null) trickView.setVisibility(View.GONE);
        }
    }

    private void showChrome() { setChrome(true); }
    private void bumpChrome() {
        main.removeCallbacks(hideChrome);
        if (chromeOn && player != null && player.isPlaying() && !menuOpen() && upNext.getVisibility() != View.VISIBLE)
            main.postDelayed(hideChrome, 4000);
    }

    // ---- 2.8.10: title time (the whole movie's timeline) vs the player's window ----

    private long itemDurMs() { return item == null ? 0 : (long) (item.optDouble("duration", 0) * 1000); }

    private long titleDurMs() {
        long w = player == null ? 0 : player.getDuration();
        return clock.durMs(itemDurMs(), w > 0 ? w : 0);
    }

    /** Where the viewer is in the title, in seconds; a start that has not been applied yet still counts. */
    private double titleNowS() {
        double now = player == null ? 0 : clock.absMs(player.getCurrentPosition()) / 1000.0;
        return Math.max(startAt, now);
    }

    /** Seek to a title time; before this stream's first segment that means a new stream starting there. */
    private void seekToTitle(long ms) {
        if (player == null) return;
        if (clock.needsRestart(ms, clock.absMs(player.getBufferedPosition()))) { startAt = ms / 1000.0; startStream(mode, startAt); return; }
        if (seekFromMs < 0) seekFromMs = clock.absMs(player.getCurrentPosition());
        seekToMs = ms;
        player.seekTo(clock.toPlayerMs(ms));
    }

    private void togglePlay() {
        if (player == null) return;
        if (player.isPlaying()) player.pause(); else player.play();
        showChrome();
        syncChrome();
    }

    private void seekBy(long ms) { seekBy(ms, false); }

    private void seekBy(long ms, boolean fromDoubleTap) {
        if (player == null) return;
        long pos = Math.max(0, clock.absMs(player.getCurrentPosition()) + ms);
        long dur = titleDurMs();
        if (dur > 0) pos = Math.min(pos, dur);
        View f = getCurrentFocus();
        if (f != null && (f == btnBack10 || f == btnFwd10)) { skipFocus = f; skipFocusAt = SystemClock.uptimeMillis(); }
        else if (repeatingSkip) skipFocusAt = SystemClock.uptimeMillis();
        else skipFocus = null;
        seekToTitle(pos);
        int dir = ms < 0 ? -1 : 1;
        showSkipCue(dir, skipCue.accumulate(dir, SystemClock.uptimeMillis()));
        if (fromDoubleTap) {
            if (trickView != null) trickView.setVisibility(View.GONE);
            return;
        }
        showTrick(pos / 1000.0);
        showChrome();
        if (trickView != null) main.postDelayed(() -> trickView.setVisibility(View.GONE), 800);
    }

    private void syncChrome() {
        if (player == null) return;
        long pos = clock.absMs(player.getCurrentPosition());
        long dur = titleDurMs();
        if (!seeking && dur > 0) {
            seek.setProgress((int) Math.min(1000, pos * 1000 / dur));
        }
        if (tEnd != null) tEnd.setText(PlayerChrome.remaining(pos, dur));
        if (tCur != null) tCur.setText(PlayerChrome.fmt(pos));
        applyPlayIcon(player.isPlaying());
        updateSkip(pos / 1000.0, dur > 0 ? dur / 1000.0 : 0);
    }

    private void updateSkip(double pos, double dur) {
        double i0 = markers == null ? -1 : markers.optDouble("intro_start", Double.NaN);
        double i1 = markers == null ? -1 : markers.optDouble("intro_end", Double.NaN);
        double c0 = markers == null ? -1 : markers.optDouble("credits_start", Double.NaN);
        boolean inIntro = !Double.isNaN(i0) && !Double.isNaN(i1) && pos >= i0 && pos < i1 - 0.4 && !skippedIntro;
        boolean inCredits = !Double.isNaN(c0) && pos >= c0;
        if (inIntro && autoSkipIntro && !skippedIntro) { skipIntro(); return; }
        if (inCredits && autoSkipCredits && !shownUpNext && !skippedCredits) { skipCredits(); return; }
        btnIntro.setVisibility(inIntro ? View.VISIBLE : View.GONE);
        btnCredits.setVisibility(inCredits && !skippedCredits ? View.VISIBLE : View.GONE);   // 2.10.8: also on a last item or a film
        if (inIntro && btnIntro.getVisibility() == View.VISIBLE && !menuOpen() && !btnIntro.isFocused())
            btnIntro.requestFocus();
        if (!cancelledUpNext && itemHasNext() && dur > 0 && pos >= Math.max(dur - 15, Double.isNaN(c0) ? dur - 15 : c0))
            showUpNext(false);
    }

    private void skipIntro() {
        skippedIntro = true;
        btnIntro.setVisibility(View.GONE);
        double i1 = markers == null ? 0 : markers.optDouble("intro_end", 0);
        if (player != null && i1 > 0) seekToTitle((long) (i1 * 1000));
    }

    /**
     * 2.10.8: with a next item show Up Next; without one the title is over.
     * 2.10.9: "over" no longer seeks to the end. That seek opened a new stream for the last 0.4 s, and
     * when the server refused it the title was reopened at its last segment (MS-117).
     */
    private void skipCredits() {
        btnCredits.setVisibility(View.GONE);
        int act = SkipControls.creditsAction(itemHasNext());
        if (act == SkipControls.CREDITS_UP_NEXT) { showUpNext(true); return; }
        skippedCredits = true;
        if (player == null) { finish(); return; }
        endTitle();
    }

    /** 2.10.9: finish the title where it stands, exactly as when the stream reaches its end. */
    private void endTitle() {
        player.pause();
        ended = true;
        saveProgress(true);
        showUpNext(true);
    }

    private boolean itemHasNext() {
        return item != null && item.optJSONObject("next") != null && item.optJSONObject("next").optLong("id", 0) > 0;
    }

    private void showUpNext(boolean force) {
        if (shownUpNext && upNext.getVisibility() == View.VISIBLE) return;
        if (!itemHasNext()) {
            if (force && ended) finish();
            return;
        }
        shownUpNext = true;
        JSONObject n = item.optJSONObject("next");
        String t = n.optString("title", "Next episode");
        if (n.optInt("season") > 0)
            t = "S" + n.optInt("season") + "E" + n.optInt("episode") + " · " + t;
        upTitle.setText(t);
        upNextLeft = 15;
        upCount.setText("Playing in 15s");
        upNext.setVisibility(View.VISIBLE);
        btnPlayNow.requestFocus();
        main.removeCallbacks(upTick);
        main.postDelayed(upTick, 1000);
    }

    private void cancelUpNext() {
        cancelledUpNext = true;
        shownUpNext = true;
        main.removeCallbacks(upTick);
        upNext.setVisibility(View.GONE);
        if (ended) finish();
    }

    private void playNext() {
        main.removeCallbacks(upTick);
        JSONObject n = item == null ? null : item.optJSONObject("next");
        if (n == null) { finish(); return; }
        saveProgress(true);
        itemId = n.optLong("id");
        startAt = 0; audioIdx = 0; subKey = ""; skippedIntro = false; shownUpNext = false; cancelledUpNext = false; skippedCredits = false;
        upNext.setVisibility(View.GONE);
        setWait(true, "Starting next episode…");
        IO.execute(this::loadAndPlay);
    }

    // ---- menus ----
    private static final int MENU_SETTINGS = 1;
    private static final int MENU_CAPTIONS = 2;
    private static final int MENU_QUALITY = 3;      // opened from its own button: no "Settings" back row
    private static final int MENU_PLAY_ON = 4;

    // ---- 2.10.0: Play on TV ----
    /** Television side: answer the command that opened this player, once. */
    private void ackPlayOn(boolean playing, String detail) {
        if (playOnId == null || playOnId.isEmpty()) return;
        String id = playOnId;
        playOnId = null;
        PlayOnListener.ack(this, id, playing, detail);
    }

    /**
     * Television side: another "Play on TV" command arrived while this player is open. The decoder
     * is given back before the new player starts (a television often has only one for 4K), and the
     * new player answers to whoever opened this one.
     */
    void replaceWith(Intent next) {
        main.removeCallbacksAndMessages(null);
        captionGen++;
        saveProgress(false);
        ackPlayOn(false, "Replaced by another title");
        if (player != null) { player.release(); player = null; }
        next.addFlags(Intent.FLAG_ACTIVITY_FORWARD_RESULT);
        startActivity(next);
        finish();
    }

    /** Phone side: list the account's televisions that have MOXMUS open. */
    private void openPlayOn() {
        if (playOnBusy || itemId == 0) return;
        playOnBusy = true;
        final String self = PlayOnListener.deviceId(this);
        IO.execute(() -> {
            String err = null;
            List<PlayOn.Target> found = new ArrayList<>();
            try {
                found = PlayOn.parseTargets(api.getText(PlayOn.TARGETS + "?self=" + self), self);
                if (found.isEmpty()) err = PlayOn.NO_TV;
            } catch (ServerApi.ApiException e) {
                err = (e.code == 404 || e.code == 405) ? PlayOn.OLD_SERVER : e.getMessage();
            } catch (Exception e) {
                err = "Couldn't reach the server";
            }
            final String msg = err;
            final List<PlayOn.Target> tvs = found;
            runOnUiThread(() -> {
                playOnBusy = false;
                if (isFinishing() || isDestroyed()) return;
                if (msg != null) { Toast.makeText(this, msg, Toast.LENGTH_LONG).show(); return; }
                menuKind = MENU_PLAY_ON;
                List<Row> rows = new ArrayList<>();
                for (int i = 0; i < tvs.size(); i++) rows.add(new Row(tvs.get(i).name, i, false));
                showMenu("Play on TV", rows, r -> { hideMenu(); sendPlayOn(tvs.get(r.value)); });
            });
        });
    }

    /** Phone side: send this title at its current position, wait for the television, then close here. */
    private void sendPlayOn(PlayOn.Target tv) {
        if (playOnBusy || player == null) return;
        playOnBusy = true;
        final boolean wasPlaying = player.getPlayWhenReady();
        final double at = titleNowS();
        player.pause();
        saveProgress(false);
        setWait(true, "Starting on " + tv.name + "\u2026");
        final String from = PlayOnListener.deviceName(this, "Phone");
        IO.execute(() -> {
            int result = PlayOn.PENDING;
            String text = tv.name + " did not answer";
            try {
                String id = api.postJson(PlayOn.SEND, PlayOn.sendBody(tv.device, itemId, at, audioIdx, subKey, from), 15_000)
                    .optString("id", "");
                if (id.isEmpty()) throw new Exception("no id");
                String q = PlayOn.STATUS + "?id=" + java.net.URLEncoder.encode(id, "UTF-8");
                for (int i = 0; i < PlayOn.CONFIRM_S && result == PlayOn.PENDING && !isFinishing(); i++) {
                    Thread.sleep(1000);
                    String st;
                    try { st = api.getText(q); } catch (ServerApi.ApiException e) { throw e; } catch (Exception e) { continue; }
                    result = PlayOn.outcome(st);
                    if (result == PlayOn.FAILED) text = PlayOn.failText(st, tv.name);
                }
            } catch (ServerApi.ApiException e) {
                result = PlayOn.FAILED;
                text = (e.code == 404 && (e.getMessage() == null || e.getMessage().startsWith("The server answered")))
                    ? tv.name + " is no longer listed" : e.getMessage();
            } catch (Exception e) {
                result = PlayOn.FAILED;
                text = "Couldn't reach the server";
            }
            final int res = result;
            final String msg = text;
            runOnUiThread(() -> {
                playOnBusy = false;
                if (isFinishing() || isDestroyed()) return;
                if (res == PlayOn.PLAYING) {
                    Toast.makeText(this, "Playing on " + tv.name, Toast.LENGTH_LONG).show();
                    finish();
                    return;
                }
                setWait(false, null);
                Toast.makeText(this, msg, Toast.LENGTH_LONG).show();
                if (wasPlaying && player != null) player.play();
            });
        });
    }
    private static final int ROW_BACK = -2;

    private void openCaptionPicker() {
        menuKind = MENU_CAPTIONS;
        openSubMenu();
    }

    private void openSettingsMenu() {
        menuKind = MENU_SETTINGS;
        List<Row> rows = new ArrayList<>();
        rows.add(new Row("Audio", 0, false));
        rows.add(new Row("Subtitles", 1, false));
        rows.add(new Row("Speed  ·  " + PlayerChrome.speedLabel(speed), 2, false));
        rows.add(new Row(fillCrop ? "Fit" : "Fill", 3, false));
        String badge = PlayerChrome.qualityBadge(mode);
        rows.add(new Row(badge.isEmpty() ? "Quality" : "Quality  ·  " + badge, 4, false));
        if (TvRemote.showWebPlayerRow(isTelevision()))
            rows.add(new Row("Use web player  ·  " + (Prefs.useWebPlayer(this) ? "On" : "Off"), 5, false));
        showMenu("Settings", rows, r -> {
            if (r.value == 0) openAudioMenu();
            else if (r.value == 1) openSubMenu();
            else if (r.value == 2) openSpeedMenu();
            else if (r.value == 3) { hideMenu(); toggleFitFill(); }
            else if (r.value == 4) openQualityMenu();
            else if (r.value == 5) toggleWebPlayer();
        });
    }

    private void openSpeedMenu() {
        menuKind = MENU_SETTINGS;
        List<Row> rows = withBack();
        for (float s : PlayerChrome.SPEEDS) {
            final float fs = s;
            rows.add(new Row(PlayerChrome.speedLabel(s), 0, Math.abs(s - speed) < 0.001f, Float.toString(fs)));
        }
        showMenu("Speed", rows, r -> {
            if (r.value == ROW_BACK) { openSettingsMenu(); return; }
            applySpeed(Float.parseFloat(r.key));
            hideMenu();
        });
    }

    private void applySpeed(float s) {
        speed = PlayerChrome.sanitizeSpeed(s);
        Prefs.setPlaybackSpeed(this, speed);
        if (player != null) player.setPlaybackParameters(new PlaybackParameters(speed));
    }

    private void toggleWebPlayer() {
        boolean on = !Prefs.useWebPlayer(this);
        Prefs.setUseWebPlayer(this, on);
        if (on) {
            hideMenu();
            handBackToWeb("Using the in-page player", false);
        } else {
            openSettingsMenu();
        }
    }

    private List<Row> withBack() {
        List<Row> rows = new ArrayList<>();
        if (menuKind == MENU_SETTINGS) rows.add(new Row("\u2190  Settings", ROW_BACK, false));
        return rows;
    }

    private void openAudioMenu() {
        JSONObject p = pb();
        JSONArray a = p == null ? null : p.optJSONArray("audio_streams");
        List<Row> rows = withBack();
        if (a == null || a.length() == 0) rows.add(new Row("Default", 0, audioIdx == 0));
        for (int i = 0; a != null && i < a.length(); i++) {
            JSONObject s = a.optJSONObject(i);
            String lab = (s.optString("title").isEmpty() ? s.optString("lang", "Audio " + (i + 1)) : s.optString("title"))
                + " · " + s.optString("codec") + (s.optInt("channels") > 0 ? " " + s.optInt("channels") + "ch" : "");
            final int idx = i;
            rows.add(new Row(lab, idx, idx == audioIdx));
        }
        showMenu("Audio", rows, r -> {
            if (r.value == ROW_BACK) { openSettingsMenu(); return; }
            audioIdx = r.value;
            hideMenu();
            startAt = titleNowS();
            // Direct play of a file uses the first audio unless we restart as remux/HLS to pick a track.
            String m = "direct".equals(mode) && audioIdx != 0 && pb() != null && (pb().optBoolean("remux") || true)
                ? (pb().optBoolean("remux") ? "remux" : firstTranscode(pb())) : mode;
            startStream(m, startAt);
        });
    }

    private void openSubMenu() {
        // Use the captions sheet (not the Settings sheet) so the list is on-screen and
        // focusable on television. Keep a Back row when this opened from Settings.
        boolean fromSettings = menuKind == MENU_SETTINGS;
        menuKind = MENU_CAPTIONS;
        JSONObject p = pb();
        JSONArray s = p == null ? null : p.optJSONArray("subtitles");
        List<Row> rows = new ArrayList<>();
        if (fromSettings) rows.add(new Row("\u2190  Settings", ROW_BACK, false));
        rows.add(new Row("Off", -1, subKey.isEmpty()));
        // 2.9.7: English tracks only (a 4K rip can carry 40 languages).
        for (int i : CaptionSwitch.menuTracks(s, subKey)) {
            JSONObject t = s.optJSONObject(i);
            if (t == null) continue;
            String lab = t.optString("label");
            if (t.optBoolean("preferred") && t.optBoolean("burn") == false && !"image".equals(t.optString("kind")))
                lab += " · recommended";
            if (t.optBoolean("burn") || "image".equals(t.optString("kind"))) lab += " · burned in";
            if (t.optInt("sync_offset_ms", 0) != 0) lab += " · aligned";
            final String key = t.optString("key");
            rows.add(new Row(lab, i, key.equals(subKey), key));
        }
        // 2.9.6: the timing rows (Timing, \u00b11 s, \u00b10.1 s, Align) were removed from this sheet.
        showMenu("Subtitles", rows, r -> {
            if (r.value == ROW_BACK) { openSettingsMenu(); return; }
            // 2.9.3: Off / text-to-text stay on the current video. Only image/PGS burn changes restart.
            CaptionSwitch.Decision d = CaptionSwitch.decide(subKey, r.key, mode, pb(), firstTranscode(pb()), streamBurned);
            subKey = d.subKey;
            hideMenu();
            if (d.action == CaptionSwitch.Action.APPLY_TEXT) {
                applyTextTrack();
                return;
            }
            if (d.action == CaptionSwitch.Action.RESTART) {
                startAt = titleNowS();
                startStream(d.mode, startAt);
            }
        });
    }

    private void openQualityMenu() {
        JSONObject p = pb();
        List<Row> rows = withBack();
        int i = 0;
        for (QualityMenu.Entry e : QualityMenu.entries(p, caps, mode)) rows.add(new Row(e.label, i++, e.selected, e.key));
        showMenu("Quality", rows, r -> {
            if (r.value == ROW_BACK) { openSettingsMenu(); return; }
            hideMenu();
            startAt = titleNowS();
            startStream(r.key, startAt);
        });
    }

    private static class Row {
        final String label; final int value; final boolean selected; String key;
        Row(String l, int v, boolean s) { label = l; value = v; selected = s; }
        /** 2.8.9: the key goes in through a constructor. An anonymous subclass initializer {@code this.key = key} read the inherited field, not the local. */
        Row(String l, int v, boolean s, String k) { this(l, v, s); key = k; }
    }
    private interface Pick { void onPick(Row r); }

    private void showMenu(String heading, List<Row> rows, Pick pick) {
        View sheet = (menuKind == MENU_CAPTIONS && captionsMenu != null) ? captionsMenu : menu;
        TextView headingView = (sheet == captionsMenu) ? captionsMenuTitle : menuTitle;
        LinearLayout list = (sheet == captionsMenu) ? captionsMenuList : menuList;
        if (sheet == null || list == null) return;
        if (menu != null && sheet != menu) menu.setVisibility(View.GONE);
        if (captionsMenu != null && sheet != captionsMenu) captionsMenu.setVisibility(View.GONE);
        if (headingView != null) headingView.setText(heading);
        list.removeAllViews();
        sheet.setVisibility(View.VISIBLE);
        showChrome();
        sheet.post(this::constrainOpenSheets);
        Button first = null, sel = null, keep = null;
        for (Row r : rows) {
            Button b = new Button(this);
            b.setText((r.selected ? "●  " : "    ") + r.label);
            b.setAllCaps(false);
            b.setTextColor(Color.WHITE);
            b.setBackgroundResource(R.drawable.player_chip);
            b.setFocusable(true);
            if (isTelevision()) {
                b.setTextSize(18);
                b.setPadding(32, 24, 32, 24);
            } else {
                b.setPadding(24, 18, 24, 18);
            }
            LinearLayout.LayoutParams lp = new LinearLayout.LayoutParams(LinearLayout.LayoutParams.MATCH_PARENT, LinearLayout.LayoutParams.WRAP_CONTENT);
            lp.topMargin = 8;
            b.setLayoutParams(lp);
            final Row rr = r;
            b.setOnClickListener(v -> pick.onPick(rr));
            list.addView(b);
            if (first == null) first = b;
            if (r.selected) sel = b;
            if (menuFocusKey != null && menuFocusKey.equals(r.key)) keep = b;
        }
        menuFocusKey = null;
        Button focus = keep != null ? keep : sel != null ? sel : first;
        // 2.9.5: on television, requestFocus before the sheet is laid out often fails, so
        // DPAD_CENTER never fires onClick and captions / quality rows appear to do nothing.
        if (focus != null) {
            focus.requestFocus();
            final Button f = focus;
            sheet.post(f::requestFocus);
        }
    }

    private void hideMenu() {
        if (menu != null) menu.setVisibility(View.GONE);
        if (captionsMenu != null) captionsMenu.setVisibility(View.GONE);
        menuKind = 0;
        if (chromeOn && btnPlay != null && isTelevision()) btnPlay.requestFocus();
        bumpChrome();
    }

    // ---- trickplay ----
    private void prefetchSheets() {
        if (trick == null) return;
        JSONArray arr = trick.optJSONArray("sheets");
        int n = arr == null ? 0 : Math.min(arr.length(), 4);
        for (int i = 0; i < n; i++) {
            try {
                Bitmap bm = api.getBitmap(arr.getString(i));
                if (bm != null) sheets.put(i, bm);
            } catch (Exception ignored) { }
        }
    }

    private void showTrick(double seconds) {
        if (trick == null || sheets.isEmpty()) { trickView.setVisibility(View.GONE); return; }
        double interval = trick.optDouble("interval", 10);
        int cols = trick.optInt("columns", 10);
        int rows = trick.optInt("rows", 10);
        int per = cols * rows;
        int idx = (int) Math.max(0, Math.floor(seconds / Math.max(interval, 0.1)));
        int count = trick.optInt("count", 0);
        if (count > 0) idx = Math.min(idx, count - 1);
        int sheet = idx / Math.max(per, 1);
        int cell = idx % Math.max(per, 1);
        Bitmap src = sheets.get(sheet);
        if (src == null) {
            final int fs = sheet;
            IO.execute(() -> {
                try {
                    JSONArray arr = trick.optJSONArray("sheets");
                    if (arr == null || fs >= arr.length()) return;
                    Bitmap bm = api.getBitmap(arr.getString(fs));
                    if (bm != null) { sheets.put(fs, bm); main.post(() -> showTrick(seconds)); }
                } catch (Exception ignored) { }
            });
            return;
        }
        int cw = src.getWidth() / cols, ch = src.getHeight() / rows;
        int cx = (cell % cols) * cw, cy = (cell / cols) * ch;
        if (cw <= 0 || ch <= 0 || cx + cw > src.getWidth() || cy + ch > src.getHeight()) return;
        try {
            trickView.setImageBitmap(Bitmap.createBitmap(src, cx, cy, cw, ch));
            trickView.setVisibility(View.VISIBLE);
        } catch (Exception ignored) { }
    }

    // ---- progress / keys / lifecycle ----
    private void sendPlayReport(String detail, boolean fatal) {
        final JSONObject body = PlayReport.build(
            itemId,
            item == null ? "" : item.optString("title"),
            mode,
            itemId < 0 || (item != null && item.optBoolean("is_remote")),
            fatal ? "fatal" : "stall",
            ((getResources().getConfiguration().uiMode
                & android.content.res.Configuration.UI_MODE_TYPE_MASK)
                == android.content.res.Configuration.UI_MODE_TYPE_TELEVISION) ? "tv" : "phone",
            false,
            "Movinite-Android/" + BuildConfigInfo.VERSION,
            caps == null ? 0 : caps.optInt("disp", caps.optInt("maxw", 0)),
            caps == null ? 0 : Math.max(caps.optInt("maxHevc", 0), caps.optInt("maxH264", 0)),
            caps != null && caps.optBoolean("hevc"),
            playStartedAt == 0 ? 0 : Math.max(0, (System.currentTimeMillis() - playStartedAt) / 1000.0),
            stalls,
            stallS,
            fatal ? PlayReport.fatalError(detail) : null);
        IO.execute(() -> {
            try { api.postJson(PlayReport.PATH, body); } catch (Exception ignored) { }
        });
    }

    /**
     * 2.10.7: run once when this player is closing and its progress save has been answered (or there
     * was nothing to save). MainActivity uses it to tell the film page, so "Resume from" is current.
     */
    static volatile Runnable closedHook;

    private void saveProgress(boolean forceEnded) { saveProgress(forceEnded, null); }

    private void saveProgress(boolean forceEnded, Runnable after) {
        long w = player == null ? 0 : player.getDuration();
        if (player == null || itemId == 0 || (w <= 0 && !forceEnded)) {
            if (after != null) after.run();
            return;
        }
        final long d = titleDurMs();
        final long p = clock.absMs(player.getCurrentPosition());
        final boolean endedNow = forceEnded || ended;
        final double pos = p / 1000.0, dur = d > 0 ? d / 1000.0 : 0;
        IO.execute(() -> {
            try {
                JSONObject b = new JSONObject();
                b.put("position", endedNow ? dur : pos);
                b.put("duration", dur);
                if (endedNow) b.put("ended", true);
                api.postJson("/api/items/" + itemId + "/progress", b);
            } catch (Exception ignored) { }
            if (after != null) after.run();
        });
    }

    @Override
    public boolean dispatchTouchEvent(MotionEvent ev) {
        if (pincher != null) pincher.onTouchEvent(ev);
        if (ev.getActionMasked() == MotionEvent.ACTION_DOWN) pinchHandled = false;
        if (gestures != null && !pinchHandled) gestures.onTouchEvent(ev);
        return super.dispatchTouchEvent(ev);
    }

    private boolean isTelevision() {
        return (getResources().getConfiguration().uiMode
            & android.content.res.Configuration.UI_MODE_TYPE_MASK)
            == android.content.res.Configuration.UI_MODE_TYPE_TELEVISION;
    }

    /** 2.9.6: every remote key keeps the controls up and makes sure a real control has focus. */
    @Override
    public boolean dispatchKeyEvent(KeyEvent e) {
        // 2.10.2: OK pressed again while the spinner from the last skip still hides the buttons. Nothing
        // has focus then, and the key used to fall through to play/pause. It means "skip again".
        int code = e.getKeyCode();
        if ((code == KeyEvent.KEYCODE_DPAD_CENTER || code == KeyEvent.KEYCODE_ENTER || code == KeyEvent.KEYCODE_NUMPAD_ENTER)
            && skipFocus != null && !skipFocus.isShown() && !menuOpen()
            && SystemClock.uptimeMillis() - skipFocusAt < 8000) {
            if (e.getAction() == KeyEvent.ACTION_DOWN && e.getRepeatCount() == 0) {
                repeatingSkip = true;
                try { seekBy(skipFocus == btnBack10 ? SkipControls.LEFT_MS : SkipControls.RIGHT_MS); }
                finally { repeatingSkip = false; }
            }
            return true;
        }
        if (e.getAction() == KeyEvent.ACTION_DOWN && chromeOn) {
            bumpChrome();
            ensureFocus();
        }
        return super.dispatchKeyEvent(e);
    }

    private void ensureFocus() {
        View f = getCurrentFocus();
        if (f != null && f.getId() != R.id.root && f.isShown()) return;
        View target = btnPlay;
        if (captionsMenu != null && captionsMenu.getVisibility() == View.VISIBLE && captionsMenuList != null
            && captionsMenuList.getChildCount() > 0) target = captionsMenuList.getChildAt(0);
        else if (menu != null && menu.getVisibility() == View.VISIBLE && menuList != null
            && menuList.getChildCount() > 0) target = menuList.getChildAt(0);
        else if (upNext != null && upNext.getVisibility() == View.VISIBLE) target = btnPlayNow;
        if (target != null && target.isShown()) target.requestFocus();
    }

    @Override
    public boolean onKeyDown(int key, KeyEvent e) {
        boolean introOn = btnIntro != null && btnIntro.getVisibility() == View.VISIBLE;
        boolean creditsOn = btnCredits != null && btnCredits.getVisibility() == View.VISIBLE;
        boolean nextOn = upNext != null && upNext.getVisibility() == View.VISIBLE;
        boolean seekOn = seek != null && seek.hasFocus();
        TvRemote.Action a = TvRemote.action(key, menuOpen(), chromeOn, seekOn, nextOn, introOn, creditsOn);
        switch (a) {
            case BACK_MENU:
                hideMenu();
                return true;
            case BACK_UPNEXT:
                cancelUpNext();
                return true;
            case BACK_HIDE_CHROME:
                setChrome(false);
                return true;
            case BACK_EXIT:
                finish();
                return true;
            case TOGGLE_PLAY_SHOW:
                togglePlay();
                if (btnPlay != null) btnPlay.requestFocus();
                return true;
            case PLAY:
                if (player != null) player.play();
                showChrome();
                return true;
            case PAUSE:
                if (player != null) player.pause();
                showChrome();
                return true;
            case SKIP_BACK:
                seekBy(SkipControls.LEFT_MS);
                return true;
            case SKIP_FWD:
                seekBy(SkipControls.RIGHT_MS);
                return true;
            case SHOW_CHROME:
                showChrome();
                if (btnPlay != null) btnPlay.requestFocus();
                return true;
            default:
                return super.onKeyDown(key, e);
        }
    }

    @SuppressWarnings("deprecation")
    private void immersive() {
        if (Build.VERSION.SDK_INT >= 30) {
            WindowInsetsController c = getWindow().getInsetsController();
            if (c != null) { c.hide(WindowInsets.Type.systemBars()); c.setSystemBarsBehavior(WindowInsetsController.BEHAVIOR_SHOW_TRANSIENT_BARS_BY_SWIPE); }
        } else {
            getWindow().getDecorView().setSystemUiVisibility(View.SYSTEM_UI_FLAG_FULLSCREEN | View.SYSTEM_UI_FLAG_HIDE_NAVIGATION
                | View.SYSTEM_UI_FLAG_IMMERSIVE_STICKY | View.SYSTEM_UI_FLAG_LAYOUT_FULLSCREEN
                | View.SYSTEM_UI_FLAG_LAYOUT_HIDE_NAVIGATION | View.SYSTEM_UI_FLAG_LAYOUT_STABLE);
        }
    }

    @Override public void onUserLeaveHint() {
        super.onUserLeaveHint();
        if (player != null && player.isPlaying()) enterPip(false);
    }

    private void enterPip(boolean fromButton) {
        if (Build.VERSION.SDK_INT >= 26
            && getPackageManager().hasSystemFeature(PackageManager.FEATURE_PICTURE_IN_PICTURE)) {
            try {
                enterPictureInPictureMode(new PictureInPictureParams.Builder()
                    .setAspectRatio(new Rational(16, 9)).build());
                return;
            } catch (Exception ignored) { }
        }
        if (fromButton)
            Toast.makeText(this, "Picture-in-picture isn't available on this device", Toast.LENGTH_SHORT).show();
    }

    @Override public void onPictureInPictureModeChanged(boolean in, android.content.res.Configuration cfg) {
        super.onPictureInPictureModeChanged(in, cfg);
        if (in) setChrome(false);
        else { immersive(); showChrome(); }
    }

    @Override protected void onStart() { super.onStart(); main.removeCallbacks(captionTick); main.post(captionTick); }
    @Override protected void onStop() { main.removeCallbacks(captionTick); super.onStop(); }
    @Override protected void onResume() { super.onResume(); immersive(); main.post(tick); main.postDelayed(save, 10000); }
    @Override protected void onPause() {
        super.onPause();
        main.removeCallbacks(tick);
        main.removeCallbacks(save);
        saveProgress(false, isFinishing() ? closedHook : null);
        if (Build.VERSION.SDK_INT < 24 || !isInPictureInPictureMode()) {
            if (player != null) player.pause();
        }
    }

    @Override
    protected void onDestroy() {
        main.removeCallbacksAndMessages(null);
        captionGen++;
        saveProgress(ended);
        PlayOn.Now n = PlayOnListener.now;
        if (n != null && n.itemId == itemId) PlayOnListener.now = null;
        ackPlayOn(false, "The TV closed it before it started");
        if (player != null) { player.release(); player = null; }
        for (Bitmap bm : sheets.values()) { if (bm != null && !bm.isRecycled()) bm.recycle(); }
        sheets.clear();
        super.onDestroy();
    }

    private static String fmt(long ms) { return PlayerChrome.fmt(ms); }

    private void setWait(boolean on, String text) {
        if (wait != null) wait.setVisibility(on ? View.VISIBLE : View.GONE);
        if (on && text != null && waitText != null) waitText.setText(text);
        applyPlayButtonVisibility();
    }

    private void applyQualityBadge(String m) {
        if (qualityBadge == null) return;
        String badge = PlayerChrome.qualityBadge(m);
        qualityBadge.setText(badge);
        qualityBadge.setVisibility(badge.isEmpty() ? View.GONE : View.VISIBLE);
    }

    private void applyPlayIcon(boolean playing) {
        if (btnPlay == null) return;
        if (btnPlay instanceof ImageButton) {
            ((ImageButton) btnPlay).setImageResource(playing ? R.drawable.ic_pause : R.drawable.ic_play);
            btnPlay.setContentDescription(playing ? "Pause" : "Play");
        } else if (btnPlay instanceof Button) {
            ((Button) btnPlay).setText(playing ? "Pause" : "Play");
        }
    }

    private void applyPlayButtonVisibility() {
        boolean waiting = wait != null && wait.getVisibility() == View.VISIBLE;
        int vis = chromeOn && !waiting ? View.VISIBLE : View.INVISIBLE;
        if (transport != null) {
            boolean was = transport.getVisibility() == View.VISIBLE;
            transport.setVisibility(vis);
            // Play could not take focus while the spinner had the transport hidden.
            if (!was && vis == View.VISIBLE && isTelevision() && !menuOpen()) {
                // 2.10.2: back from a spinner that followed a skip: give the skip button its focus back.
                if (skipFocus != null && SystemClock.uptimeMillis() - skipFocusAt < 8000 && skipFocus.isShown()) skipFocus.requestFocus();
                else ensureFocus();
            }
            return;
        }
        if (btnPlay == null) return;
        // TV play lives inside chrome.
        if (btnPlay instanceof Button) return;
        btnPlay.setVisibility(vis);
    }

    private void applySkipPadding() {
        if (skipRow == null || findViewById(R.id.btn_gear) == null) return;
        float d = getResources().getDisplayMetrics().density;
        int bottom = (int) ((chromeOn ? (isTelevision() ? 120 : 96) : 32) * d) + insetB;
        skipRow.setPadding(skipRow.getPaddingLeft() + 0, skipRow.getPaddingTop(), skipRow.getPaddingRight(), bottom);
        // Horizontal cutout inset is applied in applyChromeInsets so we don't stack it here.
    }

    private void setSeekDragging(boolean on) {
        if (seek == null) return;
        int progress = seek.getProgress();
        int bar = on ? R.drawable.player_bar_progress_active : R.drawable.player_bar_progress;
        int thumb = on ? R.drawable.player_bar_thumb_active : R.drawable.player_bar_thumb;
        if (android.os.Build.VERSION.SDK_INT >= 21) {
            seek.setProgressDrawable(getResources().getDrawable(bar, getTheme()));
            seek.setThumb(getResources().getDrawable(thumb, getTheme()));
        } else {
            seek.setProgressDrawable(getResources().getDrawable(bar));
            seek.setThumb(getResources().getDrawable(thumb));
        }
        seek.setThumbOffset((int) ((on ? 8 : 6) * getResources().getDisplayMetrics().density));
        seek.setProgress(progress);
    }

    private void applyCutoutAndEdgeToEdge() {
        try {
            Window w = getWindow();
            if (Build.VERSION.SDK_INT >= 30) {
                w.setDecorFitsSystemWindows(false);
                w.setStatusBarColor(Color.TRANSPARENT);
                w.setNavigationBarColor(Color.TRANSPARENT);
                if (Build.VERSION.SDK_INT >= 29) w.setNavigationBarContrastEnforced(false);
            }
            if (Build.VERSION.SDK_INT >= 28) {
                WindowManager.LayoutParams lp = w.getAttributes();
                if (Build.VERSION.SDK_INT >= 30)
                    lp.layoutInDisplayCutoutMode = WindowManager.LayoutParams.LAYOUT_IN_DISPLAY_CUTOUT_MODE_ALWAYS;
                else
                    lp.layoutInDisplayCutoutMode = WindowManager.LayoutParams.LAYOUT_IN_DISPLAY_CUTOUT_MODE_SHORT_EDGES;
                w.setAttributes(lp);
            }
        } catch (Throwable ignored) {
            // Cutout / edge-to-edge is best-effort; never block opening the player.
        }
    }

    private void applyChromeInsets() {
        if (chrome != null)
            chrome.setPadding(chromePadL + insetL, chromePadT + insetT, chromePadR + insetR, chromePadB + insetB);
        if (skipRow != null) {
            // Keep intro/credits clear of the camera; bottom is handled in applySkipPadding.
            float side = isTelevision() ? 48f : 20f;
            int start = (int) (side * getResources().getDisplayMetrics().density) + insetL;
            int end = (int) (side * getResources().getDisplayMetrics().density) + insetR;
            skipRow.setPadding(start, skipRow.getPaddingTop(), end, skipRow.getPaddingBottom());
        }
        applySheetEndMargins(menu, false);
        applySheetEndMargins(captionsMenu, true);
        applySkipPadding();
    }

    private void applySheetEndMargins(View sheet, boolean captions) {
        if (sheet == null || !(sheet.getLayoutParams() instanceof ViewGroup.MarginLayoutParams)) return;
        ViewGroup.MarginLayoutParams lp = (ViewGroup.MarginLayoutParams) sheet.getLayoutParams();
        float d = getResources().getDisplayMetrics().density;
        int end = (int) ((isTelevision()
            ? (captions ? 100 : 48)
            : (captions ? 52 : 16)) * d) + insetR;
        lp.setMarginEnd(end);
        sheet.setLayoutParams(lp);
    }

    private final Runnable hideSkipCue = () -> {
        fadeSkipCue(skipCueBack);
        fadeSkipCue(skipCueFwd);
    };

    private void fadeSkipCue(View v) {
        if (v == null || v.getVisibility() != View.VISIBLE) return;
        v.animate().alpha(0f).setDuration(180).withEndAction(() -> {
            v.setVisibility(View.INVISIBLE);
            v.setAlpha(1f);
        }).start();
    }

    private void showSkipCue(int dir, int signedSeconds) {
        View box = dir < 0 ? skipCueBack : skipCueFwd;
        TextView lab = dir < 0 ? skipCueBackText : skipCueFwdText;
        View other = dir < 0 ? skipCueFwd : skipCueBack;
        if (box == null || lab == null) return;
        if (other != null) {
            other.animate().cancel();
            other.setVisibility(View.INVISIBLE);
            other.setAlpha(1f);
        }
        lab.setText(SkipCue.label(signedSeconds));
        box.animate().cancel();
        box.setAlpha(1f);
        box.setVisibility(View.VISIBLE);
        int rippleId = dir < 0 ? R.id.skip_cue_back_ripple : R.id.skip_cue_fwd_ripple;
        View ripple = box.findViewById(rippleId);
        if (ripple != null) {
            ripple.animate().cancel();
            ripple.setScaleX(0.72f);
            ripple.setScaleY(0.72f);
            ripple.animate().scaleX(1.12f).scaleY(1.12f).setDuration(260).start();
        }
        main.removeCallbacks(hideSkipCue);
        main.postDelayed(hideSkipCue, 900);
    }

    private void constrainOpenSheets() {
        constrainSheet(menu);
        constrainSheet(captionsMenu);
    }

    /** Keep the gear / captions sheet below the top bar so it never covers Close. */
    private void constrainSheet(View sheet) {
        if (sheet == null || sheet.getVisibility() != View.VISIBLE) return;
        View root = findViewById(R.id.root);
        View topBar = findViewById(R.id.top_bar);
        float d = getResources().getDisplayMetrics().density;
        int rootH = root != null ? root.getHeight() : 0;
        int topReserved = insetT + (int) (56 * d);
        if (topBar != null && root != null) {
            int[] loc = new int[2], rootLoc = new int[2];
            topBar.getLocationOnScreen(loc);
            root.getLocationOnScreen(rootLoc);
            topReserved = loc[1] - rootLoc[1] + topBar.getHeight() + (int) (8 * d);
        }
        int bottomMargin = 0;
        if (sheet.getLayoutParams() instanceof ViewGroup.MarginLayoutParams)
            bottomMargin = ((ViewGroup.MarginLayoutParams) sheet.getLayoutParams()).bottomMargin;
        int max = SkipCue.sheetMaxHeight(rootH, topReserved, bottomMargin);
        View scroll = null;
        if (sheet instanceof ViewGroup) {
            ViewGroup g = (ViewGroup) sheet;
            for (int i = 0; i < g.getChildCount(); i++) {
                if (g.getChildAt(i) instanceof android.widget.ScrollView) {
                    scroll = g.getChildAt(i);
                    break;
                }
            }
        }
        if (scroll == null) return;
        int titleH = 0;
        if (sheet instanceof ViewGroup) {
            View first = ((ViewGroup) sheet).getChildAt(0);
            if (first != null && first != scroll) titleH = first.getMeasuredHeight() > 0
                ? first.getMeasuredHeight() : (int) (32 * d);
        }
        int pad = sheet.getPaddingTop() + sheet.getPaddingBottom();
        int maxScroll = Math.max((int) (80 * d), max - titleH - pad);
        ViewGroup.LayoutParams slp = scroll.getLayoutParams();
        scroll.measure(View.MeasureSpec.makeMeasureSpec(sheet.getWidth() > 0 ? sheet.getWidth()
                : (int) (300 * d), View.MeasureSpec.EXACTLY),
            View.MeasureSpec.makeMeasureSpec(0, View.MeasureSpec.UNSPECIFIED));
        if (scroll.getMeasuredHeight() > maxScroll) slp.height = maxScroll;
        else slp.height = ViewGroup.LayoutParams.WRAP_CONTENT;
        scroll.setLayoutParams(slp);
    }
}
