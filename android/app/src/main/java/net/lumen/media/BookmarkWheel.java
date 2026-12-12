package net.lumen.media;

import android.graphics.Canvas;
import android.graphics.Paint;
import android.text.TextPaint;
import android.text.TextUtils;
import android.view.MotionEvent;
import java.util.List;

/** Immutable render snapshot passed from the Android UI thread to the GL thread. */
record BookmarkWheel(List<String> labels,int selected,String title,String time,String page) {
    static final int SIZE=768;
    private static final int[][] AXES={
        {MotionEvent.AXIS_X,MotionEvent.AXIS_Y},
        {MotionEvent.AXIS_RX,MotionEvent.AXIS_RY},
        {MotionEvent.AXIS_Z,MotionEvent.AXIS_RZ},
        {MotionEvent.AXIS_HAT_X,MotionEvent.AXIS_HAT_Y}
    };
    static int direction(MotionEvent event,int count){
        float x=0,y=0,largest=.55f*.55f;
        for(int[] pair:AXES){
            float a=event.getAxisValue(pair[0]),b=event.getAxisValue(pair[1]);
            float power=a*a+b*b;
            if(power>largest){largest=power;x=a;y=b;}
        }
        if(x==0&&y==0)return -1;
        return Math.floorMod((int)Math.round(Math.atan2(x,-y)*count/(2*Math.PI)),count);
    }

    void draw(Canvas canvas){
        TextPaint paint=new TextPaint(Paint.ANTI_ALIAS_FLAG);
        paint.setTextAlign(Paint.Align.CENTER);
        final int c=SIZE/2,accent=0xff71e2ff;
        paint.setColor(0xee081421);
        canvas.drawCircle(c,c,377,paint);
        float step=360f/labels.size();
        for(int i=0;i<labels.size();i++){
            float angle=i*step-90;
            double radians=Math.toRadians(angle);
            paint.setStyle(Paint.Style.STROKE);
            paint.setStrokeWidth(130);
            paint.setColor(i==selected?accent:0xff21364b);
            canvas.drawArc(85,85,683,683,angle-step/2+1,step-2,false,paint);
            paint.setStyle(Paint.Style.FILL);
            paint.setColor(i==selected?0xff052233:0xfff1f6ff);
            paint.setFakeBoldText(i==selected);
            paint.setTextSize(32);
            canvas.drawText(labels.get(i),c+299*(float)Math.cos(radians),c+299*(float)Math.sin(radians)+11,paint);
        }
        paint.setFakeBoldText(false);
        paint.setTextSize(29);
        paint.setColor(0xffb5cfe2);
        canvas.drawText(page,c,275,paint);
        paint.setColor(accent);
        paint.setTextSize(60);
        canvas.drawText(time,c,365,paint);
        paint.setColor(0xffffffff);
        paint.setTextSize(34);
        canvas.drawText(TextUtils.ellipsize(title,paint,386,TextUtils.TruncateAt.END).toString(),c,426,paint);
        paint.setTextSize(26);
        paint.setColor(0xffb5cfe2);
        canvas.drawText("摇杆选择 · 确认键执行",c,500,paint);
    }
}
