package br.segundatela.usb;

import android.app.Activity;
import android.os.Bundle;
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

    @Override public void onCreate(Bundle state) {
        super.onCreate(state);
        getWindow().addFlags(WindowManager.LayoutParams.FLAG_KEEP_SCREEN_ON);
        LinearLayout screen = new LinearLayout(this);
        screen.setOrientation(LinearLayout.VERTICAL);
        LinearLayout controls = new LinearLayout(this);
        token = new EditText(this);
        token.setHint(R.string.session_token);
        token.setSingleLine();
        token.setInputType(InputType.TYPE_CLASS_TEXT | InputType.TYPE_TEXT_VARIATION_PASSWORD);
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
        screen.addView(controls);
        enableAudio = new CheckBox(this);
        enableAudio.setText(R.string.usb_audio);
        enableAudio.setChecked(false);
        enableAudio.setSaveEnabled(false);
        screen.addView(enableAudio);
        status = new TextView(this);
        status.setLines(2);
        status.setEllipsize(TextUtils.TruncateAt.END);
        status.setText(R.string.awaiting_usb);
        screen.addView(status);
        FrameLayout frame = new FrameLayout(this) {
            @Override protected void onMeasure(int widthSpec, int heightSpec) {
                int width = MeasureSpec.getSize(widthSpec);
                int height = MeasureSpec.getSize(heightSpec);
                int videoWidth = Math.min(width, height * 16 / 9);
                int videoHeight = videoWidth * 9 / 16;
                getChildAt(0).measure(
                        MeasureSpec.makeMeasureSpec(videoWidth, MeasureSpec.EXACTLY),
                        MeasureSpec.makeMeasureSpec(videoHeight, MeasureSpec.EXACTLY));
                setMeasuredDimension(width, height);
            }
        };
        SurfaceView player = new SurfaceView(this);
        player.getHolder().addCallback(this);
        frame.addView(player, new FrameLayout.LayoutParams(-2, -2, Gravity.CENTER));
        screen.addView(frame, new LinearLayout.LayoutParams(-1, 0, 1));
        setContentView(screen);
    }

    private void startReceiver() {
        String value = token.getText().toString().trim();
        if (receiver != null || surface == null) return;
        if (!value.matches("[0-9a-f]{32}")) {
            status.setText(R.string.invalid_token);
            return;
        }
        connect.setEnabled(false);
        disconnect.setEnabled(true);
        token.setText("");
        token.clearFocus();
        WindowInsetsController insets = getWindow().getInsetsController();
        if (insets != null) insets.hide(WindowInsets.Type.ime());
        enableAudio.setEnabled(false);
        receiver = new UsbReceiver(surface, value, enableAudio.isChecked(), (source, message, ended) ->
                runOnUiThread(() -> {
                    if (receiver != source) return;
                    status.setText(message);
                    if (ended) {
                        receiver = null;
                        enableAudio.setEnabled(true);
                        connect.setEnabled(surface != null);
                        disconnect.setEnabled(false);
                    }
                }));
        status.setText(R.string.connecting);
        Log.i(UsbReceiver.TAG, "display.mode=" + getDisplay().getMode());
        new Thread(receiver, "usb-h264-receiver").start();
    }

    private void stopReceiver() {
        if (receiver != null) receiver.close();
        disconnect.setEnabled(false);
    }

    @Override public void surfaceCreated(SurfaceHolder holder) {
        surface = holder.getSurface();
        surface.setFrameRate(60, Surface.FRAME_RATE_COMPATIBILITY_FIXED_SOURCE);
        connect.setEnabled(receiver == null);
    }

    @Override public void surfaceChanged(SurfaceHolder holder, int format, int width, int height) {}

    @Override public void surfaceDestroyed(SurfaceHolder holder) {
        surface = null;
        connect.setEnabled(false);
        stopReceiver();
    }

    @Override protected void onStop() {
        stopReceiver();
        super.onStop();
    }
}
