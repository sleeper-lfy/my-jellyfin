package net.lumen.media;

import android.content.Context;
import android.graphics.Bitmap;
import android.graphics.Canvas;
import android.graphics.Color;
import android.graphics.ColorMatrixColorFilter;
import android.graphics.LinearGradient;
import android.graphics.Paint;
import android.graphics.Rect;
import android.graphics.RectF;
import android.graphics.Shader;
import android.graphics.Typeface;
import android.text.StaticLayout;
import android.text.TextUtils;
import android.view.Gravity;
import android.view.View;
import android.widget.Button;
import android.widget.ImageView;
import androidx.appcompat.widget.AppCompatImageView;
import androidx.core.view.ViewCompat;
import android.widget.LinearLayout;
import android.widget.TextView;

import com.google.android.material.button.MaterialButton;
import com.google.android.material.progressindicator.LinearProgressIndicator;

import net.lumen.media.ui.theme.NativeActionTokens;

/** Presentation shared by the detail hero and its vertically spaced sections. */
final class DetailPresentation {
    private DetailPresentation() {}

    static void titleWeight(TextView view) {
        view.setTypeface(android.os.Build.VERSION.SDK_INT >= 28
            ? Typeface.create(Typeface.DEFAULT, 600, false)
            : Typeface.create("sans-serif-medium", Typeface.NORMAL));
    }

    static LinearLayout section(LinearLayout parent, CharSequence title) {
        Context context = parent.getContext();
        LinearLayout section = BiliMainUi.vertical(context);
        LinearLayout.LayoutParams bounds = new LinearLayout.LayoutParams(-1, -2);
        bounds.topMargin = MediaStyle.dp(context, NativeActionTokens.sectionDp());
        parent.addView(section, bounds);
        TextView label = BiliMainUi.text(context, title.toString(), 16, NativeActionTokens.onSurface(true));
        titleWeight(label);
        ViewCompat.setAccessibilityHeading(label, true);
        label.setPadding(0, 0, 0, MediaStyle.dp(context, NativeActionTokens.spaceSmDp()));
        section.addView(label);
        return section;
    }

    static LinearProgressIndicator progress(Context context, double position, double duration) {
        LinearProgressIndicator bar = new LinearProgressIndicator(BiliMainUi.material(context));
        bar.setTrackThickness(MediaStyle.dp(context, 4));
        bar.setTrackCornerRadius(MediaStyle.dp(context, 2));
        bar.setTrackStopIndicatorSize(0);
        bar.setIndicatorTrackGapSize(0);
        bar.setIndicatorColor(NativeActionTokens.primary(true));
        bar.setTrackColor(NativeActionTokens.surfaceContainerHighest(true));
        bar.setMax(100);
        bar.setProgress(duration > 0 ? (int) Math.round(Math.max(0, Math.min(100, position * 100 / duration))) : 0);
        bar.setContentDescription(context.getString(R.string.mobile_detail_progress));
        return bar;
    }

    static void pillButton(MaterialButton button) {
        Context context = button.getContext();
        button.setInsetTop(0);
        button.setInsetBottom(0);
        button.setCornerRadius(MediaStyle.dp(context, NativeActionTokens.pillButtonCornerDp()));
        button.setMaxLines(1);
        button.setHorizontallyScrolling(false);
        button.setEllipsize(TextUtils.TruncateAt.END);
        button.setTextSize(NativeActionTokens.bodyMediumSp());
    }

    static View empty(Context context, int icon, CharSequence message) {
        LinearLayout row = MediaStyle.row(context);
        row.setMinimumHeight(MediaStyle.dp(context, 48));
        row.setPadding(MediaStyle.dp(context, 12), 0, MediaStyle.dp(context, 12), 0);
        row.setBackground(MediaStyle.surface(context, NativeActionTokens.surfaceContainerLow(true), 0,
            Math.round(NativeActionTokens.cardCornerDp())));
        ImageView image = new ImageView(context);
        image.setImageResource(icon);
        image.setColorFilter(NativeActionTokens.onSurfaceVariant(true));
        image.setImportantForAccessibility(View.IMPORTANT_FOR_ACCESSIBILITY_NO);
        row.addView(image, new LinearLayout.LayoutParams(MediaStyle.dp(context, 20), MediaStyle.dp(context, 20)));
        row.addView(BiliMainUi.text(context, message.toString(), 12, NativeActionTokens.onSurfaceVariant(true)),
            new LinearLayout.LayoutParams(0, -2, 1));
        return row;
    }

    static final class Synopsis extends LinearLayout {
        private static final int COLLAPSED_LINES = 3;
        private final TextView overview;
        private final Button toggle;
        private int textWidth;

        Synopsis(Context context, String text) {
            super(context);
            setOrientation(VERTICAL);
            overview = BiliMainUi.text(context, text, 14, NativeActionTokens.onSurfaceVariant(true));
            overview.setTag("detailOverview");
            overview.setMaxLines(COLLAPSED_LINES);
            overview.setEllipsize(TextUtils.TruncateAt.END);
            addView(overview, new LayoutParams(-1, -2));
            toggle = MediaStyle.action(context);
            toggle.setTag("detailOverviewToggle");
            toggle.setText(R.string.mobile_detail_expand);
            BiliMainUi.lightAction(toggle, "", true);
            toggle.setOnClickListener(view -> {
                boolean collapsed = overview.getMaxLines() == COLLAPSED_LINES;
                overview.setMaxLines(collapsed ? Integer.MAX_VALUE : COLLAPSED_LINES);
                toggle.setText(collapsed ? R.string.mobile_detail_collapse : R.string.mobile_detail_expand);
            });
            addView(toggle, new LayoutParams(-2, -2));
        }

        @Override protected void onMeasure(int widthSpec, int heightSpec) {
            int width = MeasureSpec.getSize(widthSpec);
            if (width > 0 && width != textWidth) {
                textWidth = width;
                CharSequence text = overview.getText();
                StaticLayout lines = StaticLayout.Builder.obtain(text, 0, text.length(), overview.getPaint(), width)
                    .setBreakStrategy(overview.getBreakStrategy())
                    .setHyphenationFrequency(overview.getHyphenationFrequency())
                    .build();
                toggle.setVisibility(lines.getLineCount() > COLLAPSED_LINES ? VISIBLE : GONE);
            }
            super.onMeasure(widthSpec, heightSpec);
        }
    }

    /** The image request supplies an already decoded poster. Cache only a tiny, blurred copy. */
    static final class Backdrop extends AppCompatImageView {
        private static final float ZOOM = 1.3f;
        private static final float BRIGHTNESS = .45f;
        private static final float BLUR_DP = 40;
        private final Paint artwork = new Paint(Paint.FILTER_BITMAP_FLAG);
        private final Paint fade = new Paint();
        private final Rect area = new Rect();
        private Bitmap blur;
        private Bitmap source;

        Backdrop(Context context) {
            super(context);
            setBackgroundColor(NativeActionTokens.background(true));
            setImportantForAccessibility(IMPORTANT_FOR_ACCESSIBILITY_NO);
            artwork.setColorFilter(new ColorMatrixColorFilter(new float[]{
                BRIGHTNESS,0,0,0,0, 0,BRIGHTNESS,0,0,0, 0,0,BRIGHTNESS,0,0, 0,0,0,1,0}));
        }

        @Override public void setImageBitmap(Bitmap bitmap) {
            source = bitmap;
            rebuild();
            invalidate();
        }

        @Override protected void onSizeChanged(int width, int height, int oldWidth, int oldHeight) {
            super.onSizeChanged(width, height, oldWidth, oldHeight);
            area.set(0, 0, width, height);
            int background = NativeActionTokens.background(true);
            fade.setShader(new LinearGradient(0, 0, 0, Math.max(1, height),
                new int[]{0x33000000, 0x33000000, background}, new float[]{0f, .30f, 1f}, Shader.TileMode.CLAMP));
            rebuild();
        }

        private void rebuild() {
            if (source == null || getWidth() == 0 || getHeight() == 0) return;
            int sample = Math.max(1, MediaStyle.dp(getContext(), 8));
            int width = Math.max(1, getWidth() / sample), height = Math.max(1, getHeight() / sample);
            Bitmap reduced = Bitmap.createBitmap(width, height, Bitmap.Config.ARGB_8888);
            float scale = Math.max(width / (float) source.getWidth(), height / (float) source.getHeight()) * ZOOM;
            float insetX = (width - source.getWidth() * scale) / 2;
            float insetY = (height - source.getHeight() * scale) / 2;
            new Canvas(reduced).drawBitmap(source, null, new RectF(insetX, insetY, width - insetX, height - insetY),
                new Paint(Paint.FILTER_BITMAP_FLAG));
            int[] pixels = new int[width * height];
            int[] scratch = new int[pixels.length];
            int radius = Math.max(1, Math.round(MediaStyle.dp(getContext(), BLUR_DP) / (float) sample));
            reduced.getPixels(pixels, 0, width, 0, 0, width, height);
            soften(pixels, scratch, width, height, radius, true);
            soften(scratch, pixels, width, height, radius, false);
            reduced.setPixels(pixels, 0, width, 0, 0, width, height);
            blur = reduced;
        }

        private static void soften(int[] input, int[] output, int width, int height, int radius, boolean horizontal) {
            int count = radius * 2 + 1;
            for (int y = 0; y < height; y++) {
                for (int x = 0; x < width; x++) {
                    int red = 0, green = 0, blue = 0;
                    for (int offset = -radius; offset <= radius; offset++) {
                        int sx = horizontal ? Math.max(0, Math.min(width - 1, x + offset)) : x;
                        int sy = horizontal ? y : Math.max(0, Math.min(height - 1, y + offset));
                        int pixel = input[sy * width + sx];
                        red += Color.red(pixel);
                        green += Color.green(pixel);
                        blue += Color.blue(pixel);
                    }
                    output[y * width + x] = Color.rgb(red / count, green / count, blue / count);
                }
            }
        }

        @Override protected void onDraw(Canvas canvas) {
            if (blur == null) return;
            canvas.drawBitmap(blur, null, area, artwork);
            canvas.drawRect(area, fade);
        }
    }
}
