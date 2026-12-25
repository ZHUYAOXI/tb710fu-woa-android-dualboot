package com.tb710fu.switchwin;

import android.app.Activity;
import android.os.Bundle;
import android.os.Handler;
import android.os.Looper;
import android.view.Gravity;
import android.view.View;
import android.view.ViewGroup;
import android.widget.Button;
import android.widget.LinearLayout;
import android.widget.TextView;

import java.io.File;
import java.io.FileOutputStream;

/**
 * TB710FU 双系统切换 app：点击按钮后写入触发标记文件，
 * 设备上的 autoslot 服务（shell 身份）轮询该标记并执行与「长按音量下 3 秒」相同的切换流程
 * （to_win_watch.sh + timer 临时 root → boot HAL setActiveBootSlot(1) → reboot）。
 *
 * 标记文件路径：app 专属外部目录 getExternalFilesDir(null)/.tb710fu_switch
 * （/storage/emulated/0/Android/data/com.tb710fu.switchwin/files/.tb710fu_switch），
 * 无需 MANAGE_EXTERNAL_STORAGE 权限，shell 身份的 autoslot 服务可直接读取。
 */
public class MainActivity extends Activity {

    static final String MARKER_NAME = ".tb710fu_switch";

    private TextView mStatus;
    private Button mButton;
    private final Handler mHandler = new Handler(Looper.getMainLooper());

    @Override
    protected void onCreate(Bundle savedInstanceState) {
        super.onCreate(savedInstanceState);

        LinearLayout root = new LinearLayout(this);
        root.setOrientation(LinearLayout.VERTICAL);
        root.setGravity(Gravity.CENTER);
        root.setPadding(dp(24), dp(24), dp(24), dp(24));

        TextView title = new TextView(this);
        title.setText("TB710FU 双系统切换");
        title.setTextSize(24);
        title.setGravity(Gravity.CENTER);
        root.addView(title);

        TextView note = new TextView(this);
        note.setText("点击下方按钮：切换到 Windows 11\n（Android → Windows，自动重启）");
        note.setTextSize(16);
        note.setGravity(Gravity.CENTER);
        note.setPadding(0, dp(16), 0, dp(24));
        root.addView(note);

        mButton = new Button(this);
        mButton.setText("切换到 Windows");
        mButton.setTextSize(20);
        mButton.setAllCaps(false);
        mButton.setOnClickListener(new View.OnClickListener() {
            @Override
            public void onClick(View v) {
                triggerSwitch();
            }
        });
        root.addView(mButton, new LinearLayout.LayoutParams(
                ViewGroup.LayoutParams.MATCH_PARENT, dp(64)));

        mStatus = new TextView(this);
        mStatus.setTextSize(14);
        mStatus.setPadding(0, dp(20), 0, 0);
        mStatus.setText("就绪。标记文件：" + markerFile().getAbsolutePath());
        root.addView(mStatus);

        setContentView(root);
    }

    private File markerFile() {
        File dir = getExternalFilesDir(null);
        if (dir == null) {
            dir = new File("/sdcard/Android/data/" + getPackageName() + "/files");
        }
        return new File(dir, MARKER_NAME);
    }

    private void triggerSwitch() {
        File f = markerFile();
        try {
            File parent = f.getParentFile();
            if (parent != null && !parent.exists()) {
                parent.mkdirs();
            }
            // 每次写入不同内容（时间戳），保证 autoslot 能检测到"新一次"触发
            String payload = "switch " + System.currentTimeMillis() + "\n";
            FileOutputStream out = new FileOutputStream(f, false);
            try {
                out.write(payload.getBytes("UTF-8"));
                out.flush();
            } finally {
                out.close();
            }
            mStatus.setText("已发出切换请求，等待重启进入 Windows…\n" + f.getAbsolutePath());
            mButton.setEnabled(false);
            mButton.setText("正在切换…");
        } catch (Exception e) {
            mStatus.setText("写入触发标记失败：" + e.getClass().getSimpleName() + " " + e.getMessage());
        }
    }

    private int dp(int v) {
        return Math.round(v * getResources().getDisplayMetrics().density);
    }
}
