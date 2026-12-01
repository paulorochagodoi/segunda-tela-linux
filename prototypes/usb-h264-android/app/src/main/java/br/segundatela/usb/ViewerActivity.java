package br.segundatela.usb;

import android.app.Activity;
import android.content.res.Configuration;
import android.view.Display;
import android.os.Bundle;
import android.os.Build;
import android.graphics.Color;
import android.text.InputFilter;
import android.text.InputType;
import android.text.TextUtils;
import android.util.Log;
import android.view.Gravity;
import android.view.Surface;
import android.view.SurfaceHolder;
import android.view.SurfaceView;
import android.view.WindowInsets;
import android.view.WindowInsetsController;
import android.view.WindowManager;
import android.view.View;
import android.window.OnBackInvokedDispatcher;
import android.widget.Button;
import android.widget.CheckBox;
import android.widget.EditText;
import android.widget.FrameLayout;
import android.widget.LinearLayout;
import android.widget.TextView;

public final class ViewerActivity extends Activity implements SurfaceHolder.Callback {
    private Surface surface;
    private UsbReceiver receiver;
    private TextView status;
    private EditText token;
    private Button connect;
    private Button disconnect;
    private CheckBox enableAudio;
    private Button fullscreen;
    private LinearLayout screen;
    private boolean immersive;
    private boolean enteredForSession;
    private boolean surfaceInterrupted;
    private UsbVideoMode videoMode = UsbVideoMode.DEFAULT;
    private FrameLayout videoFrame;

    @Override public void onCreate(Bundle state) {
        super.onCreate(state);
        getWindow().addFlags(WindowManager.LayoutParams.FLAG_KEEP_SCREEN_ON);
        screen = new LinearLayout(this);
        screen.setBackgroundColor(Color.BLACK);
        screen.setOrientation(LinearLayout.VERTICAL);
        LinearLayout controls = new LinearLayout(this);
        token = new EditText(this);
        token.setHint(R.string.session_token);
        token.setSingleLine();
        token.setInputType(InputType.TYPE_CLASS_NUMBER | InputType.TYPE_NUMBER_VARIATION_PASSWORD);
        token.setFilters(new InputFilter[]{new InputFilter.LengthFilter(8)});
        token.setSaveEnabled(false);
        connect = new Button(this);
        connect.setText(R.string.connect);
        connect.setEnabled(false);
        connect.setOnClickListener(view -> startReceiver());
        disconnect = new Button(this);
        disconnect.setText(R.string.disconnect);
        disconnect.setEnabled(false);
        disconnect.setOnClickListener(view -> stopReceiver());
        controls.addView(token, new LinearLayout.LayoutParams(0, -2, 1));
        controls.addView(connect);
        controls.addView(disconnect);
        fullscreen = new Button(this);
        fullscreen.setText(R.string.fullscreen);
        fullscreen.setEnabled(false);
        fullscreen.setOnClickListener(view -> setViewingMode(true));
        controls.addView(fullscreen);
        screen.addView(controls);
        enableAudio = new CheckBox(this);
        enableAudio.setText(R.string.usb_audio);
        enableAudio.setChecked(false);
        enableAudio.setSaveEnabled(false);
        screen.addView(enableAudio);
        status = new TextView(this);
        status.setTextColor(Color.WHITE);
        status.setLines(2);
        status.setEllipsize(TextUtils.TruncateAt.END);
        status.setText(R.string.awaiting_usb);
        screen.addView(status);
        // Size from the validated HELLO; touch only toggles local controls.
        FrameLayout frame = new FrameLayout(this) {
            @Override protected void onMeasure(int widthSpec, int heightSpec) {
                int width = MeasureSpec.getSize(widthSpec);
                int height = MeasureSpec.getSize(heightSpec);
                int[] fitted = videoMode.fit(width, height);
                int videoWidth = fitted[0];
                int videoHeight = fitted[1];
                getChildAt(0).measure(
                        MeasureSpec.makeMeasureSpec(videoWidth, MeasureSpec.EXACTLY),
                        MeasureSpec.makeMeasureSpec(videoHeight, MeasureSpec.EXACTLY));
                setMeasuredDimension(width, height);
            }
        };
        videoFrame = frame;
        frame.setBackgroundColor(Color.BLACK);
        SurfaceView player = new SurfaceView(this);
        player.setContentDescription(getString(R.string.video_controls));
        player.setOnClickListener(view -> {
            if (receiver != null) setViewingMode(!immersive);
        });
        player.getHolder().addCallback(this);
        frame.addView(player, new FrameLayout.LayoutParams(
                FrameLayout.LayoutParams.MATCH_PARENT,
                FrameLayout.LayoutParams.MATCH_PARENT,
                Gravity.CENTER));
        screen.addView(frame, new LinearLayout.LayoutParams(-1, 0, 1));
        setContentView(screen);
        if (Build.VERSION.SDK_INT >= 33) {
            getOnBackInvokedDispatcher().registerOnBackInvokedCallback(
                    OnBackInvokedDispatcher.PRIORITY_DEFAULT, this::backToControls);
        }
    }

    private void startReceiver() {
        String value = token.getText().toString().trim();
        if (receiver != null || surface == null) return;
        if (!value.matches("[0-9]{8}")) {
            status.setText(R.string.invalid_token);
            return;
        }
        connect.setEnabled(false);
        disconnect.setEnabled(true);
        enteredForSession = false;
        surfaceInterrupted = false;
        token.setText("");
        token.clearFocus();
        WindowInsetsController insets = getWindow().getInsetsController();
        if (insets != null) insets.hide(WindowInsets.Type.ime());
        enableAudio.setEnabled(false);
        receiver = new UsbReceiver(surface, value, enableAudio.isChecked(), new UsbReceiver.Status() {
            @Override public void mode(UsbReceiver source, UsbVideoMode negotiated) {
                runOnUiThread(() -> {
                    if (receiver != source) return;
                    videoMode = negotiated;
                    videoFrame.requestLayout();
                    if (surface != null) surface.setFrameRate(negotiated.fps,
                            Surface.FRAME_RATE_COMPATIBILITY_FIXED_SOURCE);
                });
            }

            @Override public void update(UsbReceiver source, String message, boolean ended) {
                runOnUiThread(() -> {
                    if (receiver != source) return;
                    status.setText(ended && surfaceInterrupted
                            ? "Superfície de vídeo alterada; reconecte. " + message : message);
                    if (!ended && !enteredForSession) {
                        enteredForSession = true;
                        fullscreen.setEnabled(true);
                        setViewingMode(true);
                    }
                    if (ended) {
                        receiver = null;
                        enableAudio.setEnabled(true);
                        fullscreen.setEnabled(false);
                        setViewingMode(false);
                        connect.setEnabled(surface != null);
                        disconnect.setEnabled(false);
                    }
                });
            }
        });
        status.setText(R.string.connecting);
        Display display = getDisplay();
        Log.i(UsbReceiver.TAG, "display.mode=" + (display == null ? "indisponível" : display.getMode()));
        new Thread(receiver, "usb-h264-receiver").start();
    }

    private void setViewingMode(boolean enabled) {
        immersive = enabled;
        for (int index = 0; index < screen.getChildCount() - 1; index++) {
            screen.getChildAt(index).setVisibility(enabled ? View.GONE : View.VISIBLE);
        }
        getWindow().setDecorFitsSystemWindows(!enabled);
        WindowInsetsController controller = getWindow().getInsetsController();
        if (controller != null) {
            controller.setSystemBarsBehavior(WindowInsetsController.BEHAVIOR_SHOW_TRANSIENT_BARS_BY_SWIPE);
            if (enabled) {
                controller.hide(WindowInsets.Type.systemBars() | WindowInsets.Type.ime());
            } else {
                controller.show(WindowInsets.Type.systemBars());
            }
        }
    }

    private void backToControls() {
        if (immersive) {
            setViewingMode(false);
        } else {
            finish();
        }
    }

    @Override public void onBackPressed() {
        backToControls();
    }

    private void stopReceiver() {
        if (receiver != null) receiver.close();
        disconnect.setEnabled(false);
    }

    @Override public void surfaceCreated(SurfaceHolder holder) {
        surface = holder.getSurface();
        surface.setFrameRate(videoMode.fps, Surface.FRAME_RATE_COMPATIBILITY_FIXED_SOURCE);
        connect.setEnabled(receiver == null);
    }

    @Override public void onConfigurationChanged(Configuration configuration) {
        super.onConfigurationChanged(configuration);
        // Rotation/folding changes available bounds, not the host's wire mode.
        videoFrame.requestLayout();
    }

    @Override public void surfaceChanged(SurfaceHolder holder, int format, int width, int height) {
        videoFrame.requestLayout();
    }

    @Override public void surfaceDestroyed(SurfaceHolder holder) {
        surfaceInterrupted = receiver != null;
        surface = null;
        connect.setEnabled(false);
        stopReceiver();
    }

    @Override protected void onStop() {
        stopReceiver();
        super.onStop();
    }
}
