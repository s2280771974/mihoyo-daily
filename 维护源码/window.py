from datetime import datetime

from PySide6.QtCore import Qt, QLockFile, QTimer, QSettings
from PySide6.QtGui import QIcon
from PySide6.QtWidgets import QApplication, QWidget, QMessageBox, QScrollArea, QSizePolicy

from art import Canvas, PortraitButton, pix, colors, GAMES_ART
from daily import GAMES, TITLES, CN, OK, day, defaults, safe_error
from widgets import (box, label, button, panel, image, style, theme, Job, titlebar, glyph, emblem,
                     ScanDialog, Options, History)


class Dashboard(QWidget):
    def __init__(self, store):
        super().__init__()
        self.setObjectName("main")
        self.setWindowTitle("米游社签到助手")
        self.store = store
        self.worker = None
        self.last = None
        self.data = defaults()
        self.appearance = QSettings(str(store.folder / "appearance.ini"), QSettings.IniFormat)
        self.light = self.appearance.value("theme") == "day"
        self.setMinimumSize(662, 392)
        self.resize(832, min(608, self.screen().availableGeometry().height() - 68))
        container = box(self)
        scroll = QScrollArea()
        scroll.setWidgetResizable(True)
        scroll.setHorizontalScrollBarPolicy(Qt.ScrollBarAlwaysOff)
        container.addWidget(scroll)
        page = Canvas()
        scroll.setWidget(page)
        layout = box(page, margin=(28, 21, 28, 23))
        header = box(h=True, gap=10)
        heading = box(gap=3)
        title = box(h=True, gap=9)
        title.addWidget(label("今日签到", "h1"))
        title.addWidget(image("spark", 23))
        title.addSpacing(5)
        self.count = label("", "caption")
        title.addWidget(self.count)
        title.addStretch()
        heading.addLayout(title)
        self.date = label("", "small")
        heading.addWidget(self.date)
        header.addLayout(heading, 1)
        self.recent = button("签到记录", lambda: self.history(), "link")
        header.addWidget(self.recent)
        self.switch = button("", self.change_theme, "icon")
        self.switch.setFixedSize(40, 40)
        header.addWidget(self.switch)
        layout.addLayout(header)
        self.page_layout = layout
        self.gaps = []
        def gap(height):
            layout.addSpacing(height)
            self.gaps.append((layout.itemAt(layout.count() - 1), height))
        gap(19)
        cards = box(h=True, gap=16)
        self.rows, self.cards = {}, {}
        self.card_boxes = []
        for key, game in GAMES.items():
            card = PortraitButton(key)
            card.setSizePolicy(QSizePolicy.Ignored, QSizePolicy.Expanding)
            card.setToolTip("查看" + game["name"] + "的签到记录")
            card.clicked.connect(lambda checked=False, k=key: self.history(k))
            card_layout = box(card, margin=(17, 14, 16, 18), gap=3)
            self.card_boxes.append(card_layout)
            card_layout.addStretch()
            line = box(h=True, gap=4)
            title = label(game["name"], "portrait")
            line.addWidget(title)
            line.addStretch()
            state = label("", "muted")
            state.setAlignment(Qt.AlignCenter)
            line.addWidget(state, 0, Qt.AlignVCenter)
            card_layout.addLayout(line)
            info = label("", "detail", True)
            info.setMinimumHeight(19)
            card_layout.addWidget(info)
            for part in (title, state, info):
                part.setAttribute(Qt.WA_TransparentForMouseEvents)
            self.rows[key] = info, state
            self.cards[key] = card
            cards.addWidget(card, 1)
        layout.addLayout(cards, 1)
        gap(18)
        scheduler = panel()
        plan = box(scheduler, h=True, gap=13, margin=(16, 13, 16, 13))
        self.clock = emblem("clock")
        plan.addWidget(self.clock)
        plan_text = box(gap=4)
        plan_heading = box(h=True, gap=10)
        plan_heading.addWidget(label("每日自动签到", "title"))
        self.auto_title = label("", "small")
        plan_heading.addWidget(self.auto_title)
        plan_heading.addStretch()
        plan_text.addLayout(plan_heading)
        self.auto_info = label("", "small", True)
        plan_text.addWidget(self.auto_info)
        plan.addLayout(plan_text, 1)
        self.settings = button("签到设置", self.configure)
        plan.addWidget(self.settings)
        layout.addWidget(scheduler)
        gap(22)
        toolbar = box(h=True, gap=12)
        self.user = emblem("user", 42, 21)
        toolbar.addWidget(self.user)
        account = box(gap=3)
        byline = box(h=True, gap=8)
        self.identity = label("", "title")
        byline.addWidget(self.identity)
        self.exit_btn = button("", self.logout, "link")
        self.exit_btn.setToolTip("退出登录并清除本机数据")
        self.exit_btn.setAccessibleName("退出登录")
        self.exit_btn.setFixedSize(40, 40)
        byline.addStretch()
        account.addLayout(byline)
        self.headline = label("", "small", True)
        account.addWidget(self.headline)
        toolbar.addLayout(account, 1)
        toolbar.addWidget(self.exit_btn)
        self.query = button("仅查询", lambda: self.run(True))
        self.query.setToolTip("查询所选游戏的全部国服角色，不领取奖励")
        self.query.setFixedHeight(46)
        toolbar.addWidget(self.query)
        self.primary = button("", self.proceed, "primary")
        self.primary.setFixedHeight(48)
        self.primary.setMinimumWidth(154)
        toolbar.addWidget(self.primary)
        layout.addLayout(toolbar)
        self.hint = label("", "note", True)
        self.hint.setAlignment(Qt.AlignCenter)
        gap(16)
        layout.addWidget(self.hint)
        self.apply_theme()
        self.refresh()
        self.timer = QTimer(self)
        self.timer.timeout.connect(self.watch)
        self.timer.start(3000)

    def resizeEvent(self, event):
        super().resizeEvent(event)
        compact = self.height() < 562
        narrow = self.width() < 735
        side = 16 if narrow else 28
        self.page_layout.setContentsMargins(side, 11 if compact else 21, side, 12 if compact else 23)
        for spacer, normal in self.gaps:
            spacer.changeSize(0, 10 if compact else normal, QSizePolicy.Minimum, QSizePolicy.Fixed)
        for card, layout in zip(self.cards.values(), self.card_boxes):
            layout.setContentsMargins(12 if narrow else 17, 12, 12 if narrow else 16, 12 if compact else 18)
            card.setMinimumHeight(209 if compact else 246)
        self.page_layout.invalidate()

    def apply_theme(self):
        theme(QApplication.instance(), self.light)
        target = "切换到深色主题" if self.light else "切换到浅色主题"
        self.switch.setToolTip(target)
        self.switch.setAccessibleName(target)
        glyph(self.switch, "moon" if self.light else "sun", 19)
        glyph(self.recent, "history", 17)
        glyph(self.settings, "options", 17)
        glyph(self.exit_btn, "exit", 17)
        glyph(self.query, "search", 17)
        self.clock.setPixmap(pix("clock", 23, colors["icon"]))
        self.user.setPixmap(pix("user", 21, colors["icon"]))
        if self.isVisible():
            titlebar(self)
        self.update()

    def change_theme(self):
        self.light = not self.light
        self.appearance.setValue("theme", "day" if self.light else "night")
        self.appearance.sync()
        self.apply_theme()

    def showEvent(self, event):
        super().showEvent(event)
        titlebar(self)

    def stamp(self):
        try:
            return day(), self.store.path.stat().st_mtime_ns
        except OSError:
            return day(), 0

    def watch(self):
        if not self.worker and self.stamp() != self.last:
            self.refresh()

    def refresh(self):
        self.last = self.stamp()
        self.bad_file = False
        try:
            self.data = self.store.read()
        except Exception as exc:
            self.data = defaults()
            self.bad_file = True
            self.hint.setText(safe_error(exc))
        self.render()

    def render(self):
        today = datetime.now(CN)
        self.date.setText(f"{today.year} 年 {today.month} 月 {today.day} 日   ·   星期{'一二三四五六日'[today.weekday()]}")
        session = self.data.get("session")
        logged = session is not None
        records = self.data["history"].get(day(), {})
        enabled = self.data["games"]
        total = len(enabled)
        count = sum(records.get(k, {}).get("code") in OK for k in enabled)
        expired = any(records.get(k, {}).get("code") == "login" for k in enabled)
        self.need_login = not logged or expired
        self.count.setText(f"已完成  {count} / {total}" if logged else "")
        if self.bad_file:
            self.headline.setText("本机登录信息无法读取")
        elif not logged:
            self.headline.setText("使用米游社 App 扫码登录")
        elif expired:
            self.headline.setText("登录已失效，请重新扫码")
        elif total == count:
            self.headline.setText("今天的签到都完成了，明天见！")
        elif any(records.get(k, {}).get("code") not in OK | {None, "pending"} for k in enabled):
            self.headline.setText("部分游戏需要处理，请查看卡片提示")
        else:
            self.headline.setText(f"今天还有 {total - count} 款游戏待确认")
        status_labels = {"already": "已签到", "done": "已签到", "pending": "待签到",
                         "login": "需登录", "verify": "需验证", "error": "未完成",
                         "network": "网络异常", "first": "需首签", "empty": "无角色",
                         "unknown": "待确认"}
        for key, (info, badge) in self.rows.items():
            row = records.get(key, {})
            code = row.get("code")
            kind, detail = "muted", TITLES[key]
            if key not in enabled:
                status = "已关闭"
            elif not logged:
                status = "待登录"
            elif not code:
                status = "待查询"
            else:
                status = status_labels.get(code, "待确认")
                kind = "good" if code in OK else "muted" if code == "pending" else "bad"
                detail = row["detail"]
                if code in OK | {"pending"} and "角色" not in detail:
                    detail = "  ·  ".join(filter(None, (row.get("role"), row["at"] + " " + row["action"])))
            card = self.cards[key]
            card.inactive = key not in enabled
            card.setAccessibleName(f"{GAMES[key]['name']}，{status}，{detail}，查看签到记录")
            card.update()
            info.setStyleSheet("color:" + (GAMES_ART[key][2] if detail == TITLES[key] else "#f3f5ff") + ";")
            info.setText(detail)
            badge.setText(status)
            style(badge, kind)
        if self.data["auto"]:
            self.auto_title.setText(self.data["time"])
            self.auto_info.setText("错过设定时间，当天登录 Windows 后会再检查。")
        else:
            self.auto_title.setText("未开启")
            self.auto_info.setText("可设置每日签到时间，完成后自动退出。" if logged else
                                   "登录后可以选择游戏，设置每日签到时间。")
        style(self.auto_title, "active" if self.data["auto"] else "small")
        self.settings.setEnabled(logged)
        self.exit_btn.setVisible(logged)
        self.query.setVisible(logged and not expired)
        self.identity.setText("账号  •••• " + str(session["account"]["stuid"])[-4:] if logged else "尚未登录")
        if self.bad_file:
            self.primary.setText("清除本地数据")
        elif self.need_login:
            self.primary.setText("重新扫码" if expired else "扫码登录")
        else:
            self.primary.setText("立即签到")
        glyph(self.primary, "scan" if self.need_login else "check", 19, "#30210b")
        if self.bad_file:
            self.primary.setIcon(QIcon())
        if not self.bad_file:
            self.hint.setText("仅在本机加密保存凭据。非官方工具，自动签到可能受米游社使用规则限制。" if not logged else
                              "签到覆盖所选游戏的全部国服角色。不补签，不消耗米游币。")
        style(self.hint, "danger" if self.bad_file else "note")

    def proceed(self):
        if self.bad_file:
            self.logout()
        elif self.need_login:
            session = self.data.get("session", {})
            dialog = ScanDialog(self, self.store, session.get("device"))
            dialog.start()
            if dialog.exec():
                self.refresh()
                self.hint.setText("登录已保存。可先点「仅查询」，确认所选游戏的全部国服角色后再签到。")
            dialog.deleteLater()
        else:
            self.run(False)

    def perform(self, action, message):
        self.worker = Job(self, action)
        self.worker.notify.connect(self.progress)
        self.worker.finished.connect(self.finish)
        for part in (self.settings, self.primary, self.query, self.exit_btn):
            part.setEnabled(False)
        self.headline.setText(message)
        self.worker.start()

    def finish(self):
        worker, self.worker = self.worker, None
        worker.deleteLater()
        for part in (self.settings, self.primary, self.query, self.exit_btn):
            part.setEnabled(True)
        self.refresh()
        if worker.error:
            QMessageBox.warning(self, "操作未完成", worker.error)

    def progress(self, key, row):
        self.data["history"].setdefault(day(), {})[key] = row
        self.render()
        self.settings.setEnabled(False)
        self.headline.setText("已检查" + GAMES[key]["name"] + "，正在确认结果…")

    def run(self, read_only):
        self.perform(lambda emit: self.store.run(read_only=read_only, progress=emit),
                     "正在查询今日状态…" if read_only else "正在检查并领取今日奖励…")

    def configure(self):
        dialog = Options(self, self.data)
        if dialog.exec():
            selected = dialog.keys
            enabled, when = dialog.enabled.isChecked(), dialog.time.time().toString("HH:mm")
            self.perform(lambda emit: self.store.configure(selected, enabled, when), "正在保存签到设置…")
        dialog.deleteLater()

    def history(self, selected=None):
        dialog = History(self, self.data["history"], selected)
        dialog.exec()
        dialog.deleteLater()

    def logout(self):
        response = QMessageBox.question(
            self, "清除本机登录信息", "将关闭自动签到，删除本机登录凭据和签到记录。继续吗？",
            QMessageBox.Yes | QMessageBox.No, QMessageBox.No)
        if response == QMessageBox.Yes:
            self.perform(lambda emit: self.store.clear(), "正在清除本机数据…")

    def closeEvent(self, event):
        if self.worker:
            event.ignore()
            self.hint.setText("任务还在运行，请等本次操作完成后再关闭窗口。")
        else:
            super().closeEvent(event)


def launch(store):
    app = QApplication([])
    theme(app)
    store.folder.mkdir(parents=True, exist_ok=True)
    guard = QLockFile(str(store.folder / "window.lock"))
    guard.setStaleLockTime(0)
    if not guard.tryLock(100):
        QMessageBox.information(None, "米游社签到助手", "窗口已经打开，请在任务栏中切换。")
        return 0
    window = Dashboard(store)
    window.show()
    return app.exec()
