import sys, time
from PySide6 import QtWidgets, QtCore
from PySide6.QtMultimedia import QMediaPlayer, QAudioOutput
from PySide6.QtMultimediaWidgets import QVideoWidget
app=QtWidgets.QApplication([])
p=QMediaPlayer(); a=QAudioOutput(); p.setAudioOutput(a); v=QVideoWidget(); p.setVideoOutput(v)
p.setSource(QtCore.QUrl.fromLocalFile(r'C:\Users\admin\DoubaoWork\chats\2026-12-06\new-chat\标准色助手\视频讲解_V3.8.26_过程版\WF标准色查询助手_V3.8.26_真实操作30秒.mp4'))
p.play()
end=time.time()+8
while time.time()<end:
    app.processEvents(); time.sleep(0.1)
print('status',p.mediaStatus(),'error',p.error(),p.errorString(),'dur',p.duration())
