package net.lumen.media;

import android.app.Activity;
import android.app.AlertDialog;
import android.content.SharedPreferences;
import android.view.Gravity;
import android.view.View;
import android.widget.Button;
import android.widget.LinearLayout;
import android.widget.ScrollView;
import android.widget.TextView;
import java.util.ArrayList;
import java.util.EnumMap;
import java.util.Map;
import static net.lumen.media.ControllerBindings.Action;
import static net.lumen.media.ControllerBindings.Action.*;

/** Keep the list and focus alive while individual input captures come and go. */
final class ControllerMappingPanel {
    private final Activity activity;
    private final PlayerController controller;
    private final SharedPreferences preferences;
    private final AlertDialog dialog;
    private final Map<Action, TextView> rows = new EnumMap<>(Action.class);
    private final ScrollView[] pages = new ScrollView[3];
    private final Button[] tabs = new Button[3];
    private final Button preset;

    ControllerMappingPanel(Activity activity, PlayerController controller, SharedPreferences preferences) {
        this.activity = activity;
        this.controller = controller;
        this.preferences = preferences;
        LinearLayout root = column();
        root.setPadding(dp(12), dp(8), dp(12), dp(8));
        LinearLayout header = new LinearLayout(activity);
        header.setGravity(Gravity.CENTER_VERTICAL);
        TextView title = new TextView(activity);
        title.setText("手柄映射");
        title.setTextSize(20);
        header.addView(title, weighted());
        header.addView(button("按键测试", controller::diagnose));
        header.addView(button("完成", this::close));
        root.addView(header);

        LinearLayout navigation = new LinearLayout(activity);
        root.addView(navigation);
        String[] labels = {"播放", "VR 与视角", "设备设置"};
        for (int i=0; i<pages.length; i++) {
            int page = i;
            tabs[i] = button(labels[i], () -> select(page));
            navigation.addView(tabs[i], weighted());
            pages[i] = new ScrollView(activity);
            pages[i].addView(column());
            root.addView(pages[i], new LinearLayout.LayoutParams(-1, 0, 1));
        }
        for (Action action : Action.values()) {
            int page = switch (action) {
                case TOGGLE, PLAY, PAUSE, FORWARD, BACKWARD, NEXT_EPISODE, PREVIOUS_EPISODE, CONTROLS, NONE -> 0;
                default -> 1;
            };
            LinearLayout line = new LinearLayout(activity);
            line.setGravity(Gravity.CENTER_VERTICAL);
            TextView name = new TextView(activity);
            name.setTextSize(15);
            name.setPadding(0,dp(10),dp(4),dp(10));
            rows.put(action,name);
            line.addView(name, weighted());
            Button single = button("单键", () -> controller.capture(action));
            single.setContentDescription(action.label+" · 单键或摇杆");
            Button chord = button("组合", () -> controller.capture(action,true));
            chord.setContentDescription(action.label+" · 组合键");
            line.addView(single);
            line.addView(chord);
            Button twice=button("双击",()->controller.captureDouble(action));
            twice.setContentDescription(action.label+" · 按键或摇杆双击");
            line.addView(twice);
            body(page).addView(line);
        }
        preset = button("",controller::presets);
        body(2).addView(preset);
        body(2).addView(button("摇杆灵敏度、死区与长按时间",controller::tuning));
        body(2).addView(button("默认按键说明与已保存的映射",controller::showSaved));
        body(2).addView(button("恢复默认映射",controller::resetMappings));
        TextView hint = new TextView(activity);
        hint.setText("双击支持按键、扳机和摇杆。录入一次即可，点已绑定的功能可移除按键。");
        hint.setTextSize(13);
        root.addView(hint);
        dialog = new AlertDialog.Builder(activity).setView(root).create();
        dialog.setCanceledOnTouchOutside(false);
        dialog.setOnDismissListener(d -> controller.panelClosed(this));
        refresh();
        select(0);
    }

    private int dp(int n) { return Math.round(activity.getResources().getDisplayMetrics().density*n); }
    private LinearLayout column() {
        LinearLayout layout = new LinearLayout(activity);
        layout.setOrientation(LinearLayout.VERTICAL);
        return layout;
    }
    private LinearLayout body(int i) { return (LinearLayout)pages[i].getChildAt(0); }
    private LinearLayout.LayoutParams weighted() { return new LinearLayout.LayoutParams(0,-2,1); }
    private Button button(String label,Runnable click) {
        Button b = new Button(activity);
        b.setText(label);
        b.setTextSize(14);
        b.setMinWidth(dp(56));
        b.setMinimumWidth(dp(56));
        b.setOnClickListener(v -> click.run());
        return b;
    }
    private void select(int page) {
        for (int i=0;i<pages.length;i++) {
            pages[i].setVisibility(i==page ? View.VISIBLE : View.GONE);
            tabs[i].setEnabled(i!=page);
        }
    }
    void refresh() {
        preset.setText("VR 控制方式 · "+controller.presetLabel());
        Map<String,?> saved = preferences.getAll();
        for (Action action : rows.keySet()) {
            ArrayList<String> keys = new ArrayList<>(), names = new ArrayList<>();
            for (var entry : saved.entrySet()) {
                if (!action.name().equals(entry.getValue())) continue;
                String key = entry.getKey();
                String name = PlayerController.bindingName(key);
                if (name!=null) { keys.add(key); names.add(name); }
            }
            TextView row = rows.get(action);
            row.setText(action.label+"\n"+(names.isEmpty()?"未自定义":String.join("、", names)));
            row.setOnClickListener(v -> {
                String[] options = new String[keys.size()];
                for (int i=0;i<keys.size();i++) {
                    String key=keys.get(i);
                    String device=ControllerBindings.displayDevice(key.substring(0,key.lastIndexOf(':')));
                    options[i]="移除 "+names.get(i)+" · "+(device.isEmpty()?"通用":device);
                }
                new AlertDialog.Builder(activity).setTitle(action.label).setItems(options,
                    (d,i) -> controller.removeBinding(keys.get(i))).setNegativeButton("取消",null).show();
            });
            row.setClickable(!keys.isEmpty());
        }
    }
    void show() {
        dialog.show();
        dialog.getWindow().setLayout(Math.min(dp(680),activity.getResources().getDisplayMetrics().widthPixels),-1);
    }
    void close() { dialog.dismiss(); }
}
