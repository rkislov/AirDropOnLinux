#include <QGuiApplication>
#include <QProcess>
#include <QQmlExtensionPlugin>
#include <QQuickItem>
#include <QQuickWindow>

class NetworkRows : public QObject {
    Q_OBJECT
    Q_PROPERTY(QStringList marked READ marked NOTIFY markedChanged)
    QProcess reader;
    QStringList profiles;
    bool opened = false;

    static void collect(QQuickItem *item, QList<QObject *> &rows) {
        if (!item->isVisible())
            return;
        // plasma-nm ConnectionItem.qml, not generic list delegates.
        auto meta = item->metaObject();
        if (meta->indexOfProperty("predictableWirelessPassword") >= 0 &&
            meta->indexOfProperty("model") >= 0 && meta->indexOfProperty("icon") >= 0) {
            rows.append(item);
            return;
        }
        for (auto child : item->childItems())
            collect(child, rows);
    }

public:
    NetworkRows() {
        connect(&reader, &QProcess::finished, this, [this](int code, QProcess::ExitStatus status) {
            auto out = reader.readAllStandardOutput();
            if (code == 0 && status == QProcess::NormalExit) {
                profiles = QString::fromUtf8(out).split('\n', Qt::SkipEmptyParts);
                emit markedChanged();
            }
        });
    }
    QStringList marked() const { return profiles; }

    Q_INVOKABLE QList<QObject *> visibleRows() {
        QList<QObject *> rows;
        for (auto window : QGuiApplication::allWindows()) {
            auto quick = qobject_cast<QQuickWindow *>(window);
            if (quick && quick->isVisible() && quick->width() >= 180 && quick->height() >= 100 &&
                quick->type() != Qt::Desktop && quick->contentItem())
                collect(quick->contentItem(), rows);
        }
        if (!rows.empty() && !opened && reader.state() == QProcess::NotRunning)
            reader.start("/usr/bin/alt-phone-link", {"--hotspots"});
        opened = !rows.empty();
        return rows;
    }
signals:
    void markedChanged();
};

class PhonePlugin : public QQmlExtensionPlugin {
    Q_OBJECT
    Q_PLUGIN_METADATA(IID QQmlExtensionInterface_iid)
public:
    void registerTypes(const char *uri) override {
        qmlRegisterType<NetworkRows>(uri, 1, 0, "NetworkRows");
    }
};
#include "plugin.moc"
