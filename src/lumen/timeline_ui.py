from PySide6.QtCore import QObject,QEvent,QTimer,Qt,QPoint
from PySide6.QtWidgets import QLabel
from PySide6.QtGui import QPixmap,QImage,QPainter,QColor
from .background import run_background
from .timeline import frame


class TimelinePreview(QObject):
    def __init__(self,player):
        super().__init__(player)
        self.player=player
        self.bar=player.timeline
        self.bar.setMouseTracking(True)
        self.bar.installEventFilter(self)
        self.timer=QTimer(self,interval=160,singleShot=True)
        self.timer.timeout.connect(self.load)
        self.wanted=self.running=None
        self.popup=QLabel(player)
        self.popup.setAttribute(Qt.WidgetAttribute.WA_TransparentForMouseEvents)
        self.popup.setStyleSheet('background:#10161f;border:1px solid #557184;border-radius:6px;padding:3px;')
        self.popup.hide()

    def clear(self):
        self.timer.stop()
        self.wanted=None
        self.popup.hide()

    def eventFilter(self,obj,event):
        if event.type() in (QEvent.Type.Leave,QEvent.Type.Hide,QEvent.Type.MouseButtonRelease):
            self.clear()
        elif event.type()==QEvent.Type.MouseMove and self.player.file and self.bar.maximum()>0:
            self.x=max(0,min(self.bar.width(),int(event.position().x())))
            ms=self.bar.value() if self.bar.isSliderDown() else self.bar.maximum()*self.x//max(1,self.bar.width())
            wanted=(self.player.file['id'],ms//1000)
            if self.wanted!=wanted:
                self.wanted=wanted
                self.popup.hide()
                self.timer.start()
        return False

    def load(self):
        p=self.player
        owner=p._owner_window()
        if not self.wanted or self.running or not p.file or not hasattr(owner,'_auxiliary_jobs'):return
        key=self.running=self.wanted
        file=dict(p.file)
        directory=p.library.directory
        def read(job):
            return QImage(str(frame(directory,file,key[1],job.isInterruptionRequested)))
        def ready(image):
            from shiboken6 import isValid
            if not isValid(self) or not isValid(p):return
            self.running=None
            if self.wanted!=key:
                if self.wanted and not self.timer.isActive():self.timer.start()
                return
            if image is None or image.isNull() or not p.file or p.file['id']!=key[0]:return
            pixmap=QPixmap.fromImage(image.scaled(224,126,Qt.AspectRatioMode.KeepAspectRatio,Qt.TransformationMode.SmoothTransformation))
            hours,remainder=divmod(key[1],3600)
            minutes,seconds=divmod(remainder,60)
            stamp=f'{hours:02}:{minutes:02}:{seconds:02}' if hours else f'{minutes:02}:{seconds:02}'
            with QPainter(pixmap) as painter:
                label=painter.fontMetrics().boundingRect(stamp).adjusted(-5,-3,5,3)
                label.moveCenter(QPoint(pixmap.width()//2,pixmap.height()-label.height()//2-3))
                painter.fillRect(label,QColor(0,0,0,185))
                painter.setPen(Qt.GlobalColor.white)
                painter.drawText(label,Qt.AlignmentFlag.AlignCenter,stamp)
            self.popup.setPixmap(pixmap)
            self.popup.adjustSize()
            point=self.bar.mapTo(p,QPoint(self.x,0))
            self.popup.move(max(0,min(p.width()-self.popup.width(),point.x()-self.popup.width()//2)),
                            max(0,point.y()-self.popup.height()-8))
            self.popup.show()
            self.popup.raise_()
        run_background(owner,read,ready,lambda _:ready(None))
