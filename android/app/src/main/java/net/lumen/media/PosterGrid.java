package net.lumen.media;

import android.content.Context;
import android.view.View;
import android.view.ViewGroup;

/** Poster dimensions follow the window, including split-screen and large-font layouts. */
final class PosterGrid extends ViewGroup {
    private final int gap;
    private int columns=2;
    private float pinchDistance;
    private boolean pinching;
    private String densityKey(){return getResources().getConfiguration().orientation==2?"columns_wide":"columns_tall";}
    private void setColumns(int count){
        getContext().getSharedPreferences("catalog_grid",0).edit().putInt(densityKey(),count).apply();
        requestLayout();
    }
    void autoColumns(){setColumns(0);}
    private float span(android.view.MotionEvent event){
        return (float)Math.hypot(event.getX(1)-event.getX(0),event.getY(1)-event.getY(0));
    }
    @Override public boolean onInterceptTouchEvent(android.view.MotionEvent event){
        if(event.getActionMasked()==android.view.MotionEvent.ACTION_DOWN)pinching=false;
        if(event.getActionMasked()==android.view.MotionEvent.ACTION_POINTER_DOWN&&event.getPointerCount()==2){
            pinchDistance=span(event);pinching=true;requestDisallowInterceptTouchEvent(true);
        }
        return pinching;
    }
    @Override public boolean onTouchEvent(android.view.MotionEvent event){
        if(!pinching)return super.onTouchEvent(event);
        if(event.getActionMasked()==android.view.MotionEvent.ACTION_MOVE&&event.getPointerCount()==2){
            float now=span(event);
            if(Math.abs(now-pinchDistance)>MediaStyle.dp(getContext(),44)){
                setColumns(Math.max(1,Math.min(6,columns+(now>pinchDistance?-1:1))));
                pinchDistance=now;
            }
        }
        if(event.getActionMasked()==android.view.MotionEvent.ACTION_UP||event.getActionMasked()==android.view.MotionEvent.ACTION_CANCEL){
            pinching=false;requestDisallowInterceptTouchEvent(false);
        }
        return true;
    }
    PosterGrid(Context context){super(context);gap=MediaStyle.dp(context,MediaStyle.PAGE);}
    @Override protected void onMeasure(int ws,int hs){
        int width=MeasureSpec.getSize(ws),available=Math.max(0,width-getPaddingLeft()-getPaddingRight());
        columns=Math.max(2,Math.min(5,available/MediaStyle.dp(getContext(),165)));
        int choice=getContext().getSharedPreferences("catalog_grid",0).getInt(densityKey(),0);
        if(choice>0)columns=Math.min(choice,Math.max(1,available/MediaStyle.dp(getContext(),96)));
        int cell=Math.max(0,(available-(columns-1)*gap)/columns),height=getPaddingTop()+getPaddingBottom(),row=0,count=0;
        for(int i=0;i<getChildCount();i++){
            View child=getChildAt(i);if(child.getVisibility()==GONE)continue;
            if(child instanceof ViewGroup){ViewGroup card=(ViewGroup)child;if(card.getChildCount()>0){View art=card.getChildAt(0);ViewGroup.LayoutParams lp=art.getLayoutParams();int target=Math.round((cell-card.getPaddingLeft()-card.getPaddingRight())*1.5f);if(lp.height!=target){lp.height=target;art.setLayoutParams(lp);}}}
            child.measure(MeasureSpec.makeMeasureSpec(cell,MeasureSpec.EXACTLY),MeasureSpec.makeMeasureSpec(0,MeasureSpec.UNSPECIFIED));
            row=Math.max(row,child.getMeasuredHeight());count++;
            if(count%columns==0){height+=row+gap;row=0;}
        }
        if(count%columns!=0)height+=row;else if(count>0)height-=gap;
        setMeasuredDimension(resolveSize(width,ws),resolveSize(height,hs));
    }
    @Override protected void onLayout(boolean changed,int l,int t,int r,int b){
        int x=getPaddingLeft(),y=getPaddingTop(),row=0,column=0;
        for(int i=0;i<getChildCount();i++){View child=getChildAt(i);if(child.getVisibility()==GONE)continue;
            child.layout(x,y,x+child.getMeasuredWidth(),y+child.getMeasuredHeight());row=Math.max(row,child.getMeasuredHeight());
            if(++column==columns){x=getPaddingLeft();y+=row+gap;row=0;column=0;}else x+=child.getMeasuredWidth()+gap;
        }
    }
    @Override protected LayoutParams generateDefaultLayoutParams(){return new LayoutParams(LayoutParams.WRAP_CONTENT,LayoutParams.WRAP_CONTENT);}
}
