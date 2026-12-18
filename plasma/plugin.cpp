#include <QGuiApplication>
#include <QProcess>
#include <QTimer>
#include <QQmlContext>
#include <QPointer>
#include <QJsonDocument>
#include <QQmlExtensionPlugin>
#include <QQuickItem>
#include <QQuickWindow>

class NetworkRows : public QObject {
    Q_OBJECT
    Q_PROPERTY(QStringList marked READ marked NOTIFY markedChanged)
    Q_PROPERTY(QObject* networkList READ networkList NOTIFY listChanged)
    Q_PROPERTY(QVariantList phones READ phones NOTIFY phonesChanged)
    QPointer<QQuickItem> view;
    unsigned generation = 0;
    QVariantList devices;
    QProcess reader;
    QStringList profiles;
    bool opened = false;

    static void collect(QQuickItem *item, QList<QObject *> &rows, QQuickItem *&list) {
        if (!item->isVisible())
            return;
        // plasma-nm ConnectionItem.qml, not generic list delegates.
        auto meta = item->metaObject();
        if (item->inherits("QQuickListView") &&
            meta->indexOfProperty("currentVisibleButtonIndex") >= 0)
            list = item;
        if (meta->indexOfProperty("predictableWirelessPassword") >= 0 &&
#if QT_VERSION >= QT_VERSION_CHECK(6, 0, 0)
            meta->indexOfProperty("model") >= 0 &&
#endif
            meta->indexOfProperty("icon") >= 0) {
            rows.append(item);
            return;
        }
        for (auto child : item->childItems())
            collect(child, rows, list);
    }

public:
#if QT_VERSION < QT_VERSION_CHECK(6, 0, 0)
    // Plasma 5 exposes roles on the delegate context rather than as properties.
    Q_INVOKABLE QVariant rowModel(QObject *row) const {
        if (!row)
            return {};
        if (row->metaObject()->indexOfProperty("model") >= 0)
            return row->property("model");
        auto context = qmlContext(row);
        return context ? context->contextProperty("model") : QVariant();
    }

#endif
    QObject *networkList() const { return view; }
    QVariantList phones() const { return devices; }
    Q_INVOKABLE void connectPhone(const QString &address) {
        QProcess::startDetached("/usr/bin/alt-phone-link", {"--tether", address});
    }

    void loadPhones(QString option = "--phones") {
        auto proc = new QProcess(this);
        connect(proc, qOverload<int, QProcess::ExitStatus>(&QProcess::finished), this, [this, proc, option, epoch = generation](int code) {
            proc->deleteLater();
            if (code || !view || epoch != generation)
                return;
            const auto result = QJsonDocument::fromJson(proc->readAllStandardOutput()).toVariant().toList();
            if (devices != result) {
                devices = result;
                emit phonesChanged();
            }
            if (option == "--phones" && !devices.empty()) {
                loadPhones("--scan");
                return;
            }
            for (const auto &device : devices) {
                const auto phone = device.toMap();
                const auto mode = phone.value("profile").toString();
                if (phone.contains("state") || mode == "internet" || mode == "system-internet") {
                    QTimer::singleShot(10000, this, [this, epoch] {
                        if (view && generation == epoch)
                            loadPhones("--refresh");
                    });
                    break;
                }
            }
        });
        proc->start("/usr/bin/alt-phone-link", {option});
    }

    NetworkRows() {
        connect(&reader, qOverload<int, QProcess::ExitStatus>(&QProcess::finished), this, [this](int code, QProcess::ExitStatus status) {
            auto out = reader.readAllStandardOutput();
            if (code == 0 && status == QProcess::NormalExit) {
                profiles = QString::fromUtf8(out).split('\n', Qt::SkipEmptyParts);
                emit markedChanged();
            }
        });
    }
    QStringList marked() const { return profiles; }

    Q_INVOKABLE QList<QObject *> visibleRows() {
        QQuickItem *list = nullptr;
        QList<QObject *> rows;
        for (auto window : QGuiApplication::allWindows()) {
            auto quick = qobject_cast<QQuickWindow *>(window);
            if (quick && quick->isVisible() && quick->width() >= 180 && quick->height() >= 100 &&
                quick->type() != Qt::Desktop && quick->contentItem())
                collect(quick->contentItem(), rows, list);
        }
        if (list != view) {
            ++generation;
            view = list;
            devices.clear();
            emit phonesChanged();
            emit listChanged();
            if (view)
                loadPhones();
        }
        if (!rows.empty() && !opened && reader.state() == QProcess::NotRunning)
            reader.start("/usr/bin/alt-phone-link", QStringList{"--hotspots"});
        opened = !rows.empty();
        return rows;
    }
signals:
    void listChanged();
    void phonesChanged();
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
