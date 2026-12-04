package net.lumen.media;

import android.content.Context;
import android.text.TextUtils;
import android.view.Gravity;
import android.view.View;
import android.widget.Button;
import android.widget.ImageView;
import android.widget.LinearLayout;
import android.widget.TextView;
import org.json.JSONArray;
import org.json.JSONObject;

final class OtherVideoRows {
    interface OpenVideo {
        void open(JSONObject video, int index);
    }
    interface LoadImage {
        void load(ImageView image, String path);
    }

    static View folder(Context context, JSONObject folder, Runnable open, OpenVideo play,
                       OpenVideo details, LoadImage loadImage) {
        LinearLayout body = BiliMainUi.vertical(context);
        body.setPadding(dp(context, 10), dp(context, 4), dp(context, 10), dp(context, 8));
        String name = folder.optString("name");
        LinearLayout heading = MediaStyle.row(context);
        heading.setGravity(Gravity.CENTER_VERTICAL);
        Button header = MediaStyle.action(context);
        header.setText(name);
        header.setContentDescription("打开" + name + "，共 " + folder.optInt("count") + " 个视频");
        BiliMainUi.lightAction(header, "folder", false);
        header.setGravity(Gravity.START | Gravity.CENTER_VERTICAL);
        header.setMinHeight(dp(context, 48));
        header.setSingleLine(true);
        header.setEllipsize(TextUtils.TruncateAt.END);
        header.setTag("otherFolder:" + folder.optString("id"));
        header.setOnClickListener(view -> open.run());
        heading.addView(header, new LinearLayout.LayoutParams(0, -2, 1));
        TextView count = label(context, folder.optInt("count") + " 个视频 ›", 12, MediaStyle.MUTED);
        count.setMinHeight(dp(context, 48));
        count.setGravity(Gravity.CENTER_VERTICAL);
        count.setOnClickListener(view -> open.run());
        heading.addView(count);
        body.addView(heading);
        String location = folder.optString("location");
        if (!location.isEmpty()) body.addView(label(context, location, 12, MediaStyle.MUTED));
        JSONArray videos = folder.optJSONArray("videos");
        JSONObject preview = videos == null ? null : videos.optJSONObject(0);
        if (preview != null) body.addView(video(context, preview, 0, false, play, details, loadImage));
        return BiliMainUi.groupCard(context, body);
    }

    static View video(Context context, JSONObject video, int index, boolean showFolder, OpenVideo play,
                      OpenVideo details, LoadImage loadImage) {
        String name = video.optString("title");
        LinearLayout row = MediaStyle.row(context);
        row.setGravity(Gravity.CENTER_VERTICAL);
        row.setPadding(0, dp(context, 4), 0, dp(context, 4));
        row.setTag("otherVideo:" + video.optLong("file_id"));
        ImageView image = BiliMainUi.roundedPoster(context);
        image.setScaleType(ImageView.ScaleType.CENTER_CROP);
        MediaStyle.artwork(image);
        row.addView(image, new LinearLayout.LayoutParams(dp(context, 88), dp(context, 50)));
        loadImage.load(image, video.optString("thumbnail"));

        LinearLayout info = BiliMainUi.vertical(context);
        info.setPadding(dp(context, 8), 0, dp(context, 3), 0);
        info.addView(label(context, name, 14, MediaStyle.TEXT));
        boolean continuing = video.optDouble("position", 0) > 0 && !video.optBoolean("completed");
        String duration = video.optDouble("duration", 0) > 0 ? time(video.optDouble("duration")) : "时长未知";
        String meta = showFolder ? video.optString("folder_name") + " · " + video.optString("added") + " · " + duration : duration;
        if (continuing) meta += " · 已看 " + time(video.optDouble("position"));
        info.addView(label(context, meta, 12, MediaStyle.MUTED));
        if (continuing && video.optDouble("duration", 0) > 0)
            info.addView(DetailPresentation.progress(context, video.optDouble("position"),video.optDouble("duration")),
                    new LinearLayout.LayoutParams(-1, dp(context, 3)));
        row.addView(info, new LinearLayout.LayoutParams(0, -2, 1));
        info.setFocusable(true);
        info.setContentDescription("查看详情 · " + name);
        info.setOnClickListener(view -> details.open(video, index));

        Button action = MediaStyle.action(context);
        action.setText(continuing ? "继续" : "播放");
        BiliMainUi.lightAction(action, "", continuing);
        action.setMinWidth(0);
        action.setMinimumWidth(0);
        action.setPadding(0, 0, 0, 0);
        action.setContentDescription(action.getText() + " · " + name);
        action.setTag("otherPlay:" + video.optLong("file_id"));
        action.setOnClickListener(view -> play.open(video, index));
        row.addView(action, new LinearLayout.LayoutParams(dp(context, 56), dp(context, 48)));
        return row;
    }

    private static TextView label(Context context, String value, int size, int color) {
        TextView view = BiliMainUi.text(context, value, size, color);
        view.setMaxLines(2);
        view.setEllipsize(TextUtils.TruncateAt.END);
        return view;
    }

    private static int dp(Context context, float value) {
        return MediaStyle.dp(context, value);
    }

    private static String time(double seconds) {
        long value = Math.max(0, (long) seconds);
        return value >= 3600
                ? String.format(java.util.Locale.ROOT, "%d:%02d:%02d", value / 3600, value / 60 % 60, value % 60)
                : String.format(java.util.Locale.ROOT, "%d:%02d", value / 60, value % 60);
    }

    private OtherVideoRows() {}
}
