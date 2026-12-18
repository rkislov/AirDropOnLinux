# Запросы о совместимости Phone Link с Instant Hotspot

Черновики не отправлены. Apple [просит разделять независимые аспекты совместимости](https://developer.apple.com/support/interoperability-requests). Для этой формы нужно действующее участие в Apple Developer Program с принятыми актуальными условиями. Для ЕС предусмотрен [отдельный процесс](https://developer.apple.com/support/ios-interoperability/).

## 1. User-authorized enrollment of a Linux desktop for Instant Hotspot

Phone Link is an open-source desktop application for ALT Linux p11 with GNOME and KDE integration. We want an iPhone owner to authorize their own Linux computer for the single purpose of using Instant Hotspot. The desktop can be online during initial enrollment. The iPhone should require no companion app, management profile or Shortcuts automation.

Does Apple offer a supported way to enroll this client and verify its eligibility for Instant Hotspot? If so, please provide the enrollment documentation, platform requirements, test environment, distribution conditions and revocation procedure. Can enrollment be completed on the desktop with standard Apple Account approval, without changing settings on the iPhone?

If this capability is unavailable, please consider an Apple-hosted authorization flow with a revocable grant limited to this computer and this feature. The application should never receive the Apple Account password or access the owner's files, messages or other iCloud data.

## 2. User-initiated activation of Instant Hotspot from an authorized Linux desktop

Phone Link integrates with the standard GNOME and KDE network menus on ALT Linux p11. This request concerns the connection step after Apple has authorized the desktop for Instant Hotspot.

The owner selects their own nearby iPhone once in the network menu. The desktop starts offline with no saved Wi-Fi profile for the phone. The iPhone is locked with Allow Others to Join off. Both devices have Bluetooth and Wi-Fi enabled. The mobile plan supports tethering. No Mac relay, management profile, iOS companion app or automation is available.

Can an authorized third-party desktop discover eligible phones and request a Wi-Fi connection in this state? Please specify supported OS versions, lock-state restrictions, whether the desktop needs an existing internet connection, and how the client receives an explicit refusal or revocation.

If no interface exists, please consider a user-initiated connection API that works with Linux NetworkManager. Opening the menu alone should never activate cellular sharing. A revoked or unauthorized client should neither identify the owner nor start the hotspot.
