"""Built-in categories for TrueNAS apps on the Home Lab dashboard's Applications tab, by the app's name.

TrueNAS Apps doesn't pass on TrueNAS's catalog categories, so the dashboard brings its own: the apps people commonly
run, each in one category, and every app on the awesome-selfhosted list
(github.com/awesome-selfhosted/awesome-selfhosted), by the list's sections. An app named like a known one
("paperless-ngx", "jellyfin-2") gets its category; any other app goes under Other.
"""

OTHER = "Other"

# Shown in this order; each with its icon and the apps (TrueNAS app names, lower case) that belong to it
CATEGORIES: tuple[tuple[str, str, tuple[str, ...]], ...] = (
    (
        "Media",
        "mdi:movie-open-outline",
        (
            "arr-dashboard",
            "audiobookshelf",
            "bazarr",
            "calibre",
            "calibre-web",
            "emby",
            "grimmory",
            "booklore",
            "immich",
            "jellyfin",
            "jellyseerr",
            "kavita",
            "komga",
            "lidarr",
            "metube",
            "music-assistant",
            "navidrome",
            "overseerr",
            "photoprism",
            "pinchflat",
            "plex",
            "prowlarr",
            "qbittorrent",
            "radarr",
            "read-me-a-book",
            "readarr",
            "sabnzbd",
            "nzbget",
            "sonarr",
            "tautulli",
            "tdarr",
            "transmission",
            "deluge",
            "twitch-multiview",
            "handbrake",
            "ombi",
            "whisparr",
            "jackett",
            "flaresolverr",
            "unpackerr",
            "recyclarr",
        ),
    ),
    (
        "Games",
        "mdi:gamepad-variant-outline",
        ("minecraft", "minecraft-crafty", "crafty-controller", "romm", "pterodactyl"),
    ),
    (
        "Productivity",
        "mdi:briefcase-outline",
        (
            "actual-budget",
            "bill-fetcher",
            "bookstack",
            "firefly-iii",
            "firefox",
            "freshrss",
            "joplin",
            "linkwarden",
            "mealie",
            "nextcloud",
            "onlyoffice",
            "collabora",
            "paperless",
            "paperless-ngx",
            "radicale",
            "recipes",
            "tandoor",
            "searxng",
            "stirling-pdf",
            "sure-finance",
            "trilium",
            "vikunja",
            "wikijs",
            "memos",
            "mattermost",
            "excalidraw",
            "kasm",
            "karakeep",
            "hoarder",
            "wallabag",
            "miniflux",
            "baikal",
            "planka",
            "outline",
            "docmost",
            "chromium",
        ),
    ),
    (
        "Development",
        "mdi:code-braces",
        (
            "code-server",
            "gitea",
            "gitea-watcher",
            "forgejo",
            "gitlab",
            "jenkins",
            "woodpecker",
            "drone",
            "n8n",
            "it-tools",
        ),
    ),
    (
        "Home Automation",
        "mdi:home-automation",
        (
            "home-assistant",
            "homeassistant",
            "esphome",
            "frigate",
            "mosquitto",
            "node-red",
            "wyoming-protocol",
            "wyoming-whisper",
            "wyoming-piper",
            "zigbee-server",
            "zigbee2mqtt",
            "zwave-js-ui",
            "scrypted",
            "homebridge",
            "go2rtc",
        ),
    ),
    ("AI", "mdi:robot-outline", ("ollama", "open-webui", "localai", "comfyui", "stable-diffusion", "whisper")),
    (
        "Networking",
        "mdi:lan",
        (
            "adguard-home",
            "caddy",
            "cloudflared",
            "ddns-updater",
            "gluetun",
            "nginx-proxy-manager",
            "pihole",
            "pi-hole",
            "tailscale",
            "traefik",
            "unbound",
            "wg-easy",
            "wireguard",
            "unifi-controller",
            "unifi",
            "netbird",
            "headscale",
            "rustdesk",
            "netbox",
        ),
    ),
    (
        "Security",
        "mdi:shield-lock-outline",
        ("authelia", "authentik", "crowdsec", "keycloak", "vaultwarden", "bitwarden"),
    ),
    (
        "Storage",
        "mdi:harddisk",
        (
            "truenas",
            "truenas-backup",
            "syncthing",
            "minio",
            "restic",
            "duplicati",
            "kopia",
            "rclone",
            "seafile",
            "filebrowser",
            "urbackup",
            "backrest",
            "storj",
        ),
    ),
    (
        "Monitoring",
        "mdi:chart-line",
        (
            "dozzle",
            "glances",
            "grafana",
            "influxdb",
            "loki",
            "netdata",
            "prometheus",
            "scrutiny",
            "uptime-kuma",
            "portainer",
            "dockge",
            "homepage",
            "homarr",
            "heimdall",
            "dashy",
            "speedtest-tracker",
            "smokeping",
            "gotify",
            "ntfy",
            "watchtower",
            "diun",
        ),
    ),
)
# From awesome-selfhosted's list, by its sections; names written as TrueNAS writes app names. Generic words
# ("docs", "drop", "task"...) are left out, so they can't misfile an app of yours.
LISTED: dict[str, str] = {
    "Media": (
        "ampache atsumeru audioserve azuracast beets bindery bittorrent-tracker bittorrenttracker black-candy "
        "blackcandy booklogr botwave calibre-web-automated calibreweb calibrewebautomated channeltube cheezypizza "
        "chevereto chronoframe clipbucket cmyflix cytube damselfly dashbeam deleterr downtify elengrab ente "
        "funkwhale gerbera gonic homegallery hometube houndarr icecast-2 icecast2 immich-kiosk immichkiosk inkheart "
        "invidious kapowarr karaoke-eternal karaokeeternal kiwix-serve kiwixserve kodi koel kyoo librephotos "
        "libretime lidatube lidify lingarr lms lychee lyrion-music-server lyrionmusicserver mediacms mediagoblin "
        "mediamtx medusa meelo memtly mistserver mkvpriority moode-audio moodeaudio mopidy mpd mstream "
        "multi-scrobbler multiscrobbler musikcube mymangadb mytube navidrome-music-server navidromemusicserver "
        "nefarious nextcloud-memories nextcloudmemories nymphcast ovenmediaengine owncast peertube photofield "
        "photoview pigallery-2 pigallery2 pinepods piwigo podfetch privydrop rapidbay ratelog reaparr relaytv "
        "restreamer rygel seerr slskd snapcast spis srs stash stretto stump supysonic swingmusic synctube "
        "this-week-in-past thisweekinpast thumbor tiramisu trackwatch tube-archivist tubearchivist tubesync "
        "videolan-client videolanclient vod2pod-rss vod2podrss watcharr webtor ydl-api-ng ydlaping youtarr "
        "youtube-dl-nas youtubedl-server youtubedlnas youtubedlserver zenphoto"
    ),
    "Games": (
        "0-a-d 0ad a-dark-room adarkroom auto-mcs automcs calagopus craftycontroller ddracenetwork digibuzzer "
        "easywi gameap gameyfin gaseous-server gaseousserver hypersomnia lancache lila linuxgsm luanti mindustry "
        "minus-games minusgames mta-sa mtasa openttd ownfoil pelican-panel pelicanpanel piqueserver pkvault posio "
        "pufferpanel razzia red-eclipse-2 redeclipse2 retroarr retrom scribble-rs scribblers sourcebansplusplus "
        "sunshine suroi the-battle-for-wesnoth thebattleforwesnoth veloren zero-k zerok"
    ),
    "Productivity": (
        "1time 2fauth 4ga-boards 4gaboards acp-admin acpadmin activitywatch actual admidio adventurelog aimeos "
        "airtrail akkoma aleph alf-io alfio alfresco-community-edition alfrescocommunityedition amgix amusewiki "
        "anchr anonaddy antville anubis anycable apache-solr apachesolr apostrophe appflowy apprise artalk "
        "asciinema asmbb asterisk atomic-server atomicserver automad b1gmail ba-kal baby-buddy babybuddy "
        "backdrop-cms backdropcms bagisto bakal bar-assistant barassistant beaver-habit-tracker beaverhabittracker "
        "bentopdf betula bicimon bigbluebutton bigcapital binpastes bitcart bitpoll blinko bloglite bludit bolt-cms "
        "boltcms bottle-rocket bottlerocket btcpay-server btcpayserver bubo-reader buboreader buddypress "
        "budget-board budgetboard bugpin bugzilla buku bytestash cal-diy caldiy cannery canvas-lms canvaslms "
        "cellarboss centrifugo chamilo-lms chamilolms chasquid chhoto-url chhotourl chitchatter chiyogami "
        "chobble-tickets chobbletickets christmas-community christmascommunity chyrp-lite chyrplite citadel claper "
        "clearflask clipcascade cloudlog cms-made-simple cmsmadesimple cncjs cockpit colanode "
        "collabora-online-development-edition collaboraonlinedevelopmentedition commafeed concrete-5-cms "
        "concrete5cms conduit contao continuwuity converse-js conversejs convertx cookcli coreshop corteza couchcms "
        "courier-mta couriermta cozy-cloud cozycloud cryptpad cups cyberchef cypht cyrus-imap cyrusimap dailytxt "
        "databag davical davis davmail dawarich dayglance debops depay diaspora digiboard digibunch digicard "
        "digicut digiface digiflashcards digimerge digimindmap digipad digiquiz digiread digiscreen digislides "
        "digisteps digistorm digitools digitranscode digiview digiwall digiwords discourse django-crm django-wiki "
        "djangocrm djangowiki docassemble docat docker-mailserver dockermailserver docmost-community-edition "
        "docmostcommunityedition docspell documenso documize docuseal dokuwiki dolibarr domain-locker domainlocker "
        "domjudge donetick dotclear dovecot dpaste dragonfly draw-io drawio drupal drupal-commerce drupalcommerce "
        "dspace dvinyl easy-appointments easyappointments ech0 econumo edx egroupware ejabberd elabftw element elgg "
        "emailrelay endurain enigma-1-2-bbs enigma12bbs eprints ergo erpnext esmira espial espocrm etherpad "
        "eventschedule ever-gauzy evergauzy evergreen evershop everydocs exim expensave expressa ezbookkeeping "
        "f-droid family-accounting-tool familyaccountingtool farmos fava faved fdroid feather-wiki featherwiki "
        "fedora-commons-repository fedoracommonsrepository feeds-fun feedsfun fess fider fireflyiii "
        "firefox-account-server firefoxaccountserver fittrackee flarum flatnotes flatpress flexisip flink fluidd "
        "fluxer flyimg foodcoopshop foodsoft fork-recipes forkrecipes formbricks fossbilling framadate "
        "frappe-helpdesk frappe-hr frappehelpdesk frappehr freepbx freescout freeswitch friendica fusionpbx galene "
        "galette gancio garlic-hub garlichub gathio geeftlist genea-app geneaapp geneweb geo2tz ghost ghostfolio "
        "gibbon gitit glitchtip globaleaks glowing-bear glowingbear gnunet goeland google-webfonts-helper "
        "googlewebfontshelper gotenberg gotosocial gramps-web grampsweb graphhopper grist grocy group-office "
        "groupoffice grr habitica hamsterbase-tasks hamsterbasetasks haraka hatsu hedgedoc heyform hi-events "
        "hievents hitobito hive-pal hivepal homebox hortusfox htmly hubzilla humhub hyperkitty hyperswitch hyphanet "
        "i-librarian iceshrimp-net iceshrimpnet ihatemoney ilias ilibrarian imgcompress inboxen indico "
        "infisical-community-edition infisicalcommunityedition inginious inspircd inveniordm inventaire inventree "
        "invoiceplane invoiceshelf iredmail islandora isponsorblocktv isso it-tools-by-sharevb itflow "
        "ittoolsbysharevb jami janus jarr jelu jetlog jitsi-meet jitsi-video-bridge jitsimeet jitsivideobridge "
        "joomla jotty juntagrico kamailio kan kanboard kasm-workspaces kasmworkspaces keeper-sh keepersh keila "
        "kept-notes keptnotes keystonejs kill-bill killbill kimai kiwi-irc kiwiirc koha koillection krayin kresus "
        "kriss-feed krissfeed kutt lago languagetool leafwiki ledgersmb leed lemmy lesma libervia libre-translate "
        "librebooking libredesk librekb libretranslate limesurvey linkace linkding linuxcnc listaway listmonk "
        "live-helper-chat livebook livehelperchat local-content-share localcontentshare localess loomio lubelogger "
        "maddy-mail-server maddymailserver magento-open-source magentoopensource mail-in-a-box mailcow mailinabox "
        "mailman mailu mainsail manage-my-damn-life managemeals managemydamnlife manticore-search manticoresearch "
        "mantisbt many-notes manyfold manynotes mastodon mataroa mautic mayan-edms mayanedms mediawiki medusajs "
        "meetable meilisearch meme-search memesearch memex mere-medical meremedical minthcm mirotalk-c2c "
        "mirotalk-p2p mirotalk-sfu mirotalkc2c mirotalkp2p mirotalksfu mirumoji misago misskey mlmmj mobilizon "
        "modoboa modx mongooseim moodle mosparo motion-tools motiontools movary movim mox mumble mybb "
        "mybucks-online mybucksonline mycart myfin-budget myfinbudget mytinytodo neko neonlink neos neverkin "
        "newsblur newspipe nextgis-web nextgisweb ngircd nodebb nogon nominatim noosfero not-th-re note-mark "
        "notediscovery notemark notifo notthre novu nullboard nutritrace octobot octoprint ocular odoo ofbiz omeka "
        "omnitools one-time-secret onetimesecret open-eclass open-food-network open-meteo open-quartermaster "
        "open-source-pos open-source-routing-machine openbudgeteer opencart openeclass openelis-global "
        "openelisglobal openemr openfire openfoodnetwork opengist openhabittracker openmeetings openmeteo openolat "
        "openolitor openquartermaster openreader openrouteservice opensearch opensign opensips openslides opensmtpd "
        "opensourcepos opensourceroutingmachine openstreetmap opentripplanner openwa openziti operational-co "
        "operationalco opnform orkyo-community orkyocommunity osem ossn otobo ots otter-wiki otterwiki "
        "our-shopping-list ourshoppinglist overleaf owntracks-recorder owntracksrecorder p-nskelisten paaster "
        "pacebin paperlessngx papermerge papra part-db partdb password-pusher passwordpusher pastefy payload-cms "
        "payloadcms pdfding penpot phpbb phplist piefed pimcore pixelfed plainpad pleroma plone plugnmeet plumio "
        "pluxml pmwiki pnskelisten pomjs postfix postorius prestashop pretalx pretix privatebin prosody-im "
        "prosodyim publify pushbits pushword qloapps qpixel qst quassel-irc quasselirc rallly raneto re-director "
        "reactive-resume reactiveresume readeck readflow receipt-wrangler receiptwrangler recipesage recipya redaxo "
        "redirector redlib rei3 relaticle remark42 request-tracker requesttracker rero-ils reroils retroshare "
        "revealjs revive-adserver reviveadserver robust-irc robustirc rocket-chat rocketchat rosariosis roundcube "
        "roundup-issue-tracker roundupissuetracker routr rs-short rss-bridge rss-monster rss2email rssbridge "
        "rsshort rsshub rssmonster rustrak rustypaste s-cart sabredav saleor salut-toi saluttoi sama samvera-hyrax "
        "samverahyrax sane-network-scanning sanenetworkscanning scart schleuder scoold screego seatsurfing seeddms "
        "selfoss sendmail serendipity servas shaarli shhh shiori shkeeper shlink shopware-community-edition "
        "shopwarecommunityedition signature-pdf signaturepdf silverbullet silverstripe simple-machines-forum "
        "simple-nixos-mailserver simple-url-shortener simpledms simplelogin simplemachinesforum "
        "simplenixosmailserver simpleurlshortener simplex-chat simplexchat sip3 sipcapture-homer sipcapturehomer "
        "siyuan snapotter snappymail snikket snipo snypy socialhome sogo solidinvoice solidtime solidus sosse "
        "spectrum-2 spectrum2 spip spoolman spree-commerce spreecommerce squidex squirrelmail stalwart-mail-server "
        "stalwartmailserver standard-notes standardnotes stirlingpdf stoat strapi string-is stringer stringis "
        "suitecrm sup3rs3cretmes5age super-productivity superdesk superproductivity sure surmai sylius sympa "
        "synapse syncmarks talkyard tamari task-keeper taskkeeper tasks-md tasksmd taskwarrior teammapper teikei "
        "teleport tellor teslamate textpattern the-lounge thelia thelounge tiddlywiki tigase tiki tiledesk "
        "tileserver-gl tileservergl timetagger timetracker tine tinode tiny-tiny-rss tinyfeed tinytinyrss tox "
        "traccar tracim tracks traggo transmute triliumnext-notes triliumnextnotes tryton tududi turtl tuwunel "
        "twenty typebot typemill typesense typo3 umbraco unrealircd upvote-rss upvoterss url-to-png urltopng "
        "usertour vanilla-cookbook vanillacookbook vendure vouchervault vvveb-cms vvvebcms wackowiki wagtail wakapi "
        "wallos wanderer warracker wastebin wavelog wazo wbo websurfx webtrees weechat weewx wekan wetty wger "
        "what-to-cook whattocook wiki-go wiki-js wikidocs wikigo wikiss wildduck will-be-done willbedone wintercms "
        "wondercms woocommerce wordpress writefreely wygiwyh xandikos xwiki yacy yaffa yamtrack yarn-social "
        "yarnsocial yarr yeti-switch yetiswitch yopass yourls zammad zero-totp zerototp ziit zim "
        "zimbra-collaboration zimbracollaboration znc zulip"
    ),
    "Development": (
        "aastro accent activepieces adminer apache-airflow apacheairflow appsmith appwrite atheos automatisch "
        "azimutt baserow bencher bookbounty bytebase cgit changedetection-io changedetectionio chartbrew chartdb "
        "chiefonboarding cloudbeaver coder codeserver cronicle cronmaster d9 dagu databunker datannur datasette "
        "discount-bandit discountbandit dittofeed drawdb dreamfactory eclipse-che eclipseche featbit flagsmith "
        "flipt flowctl fossil fredy fusio gerrit gitbucket go-feature-flag gocron gofeatureflag gogs graphweaver "
        "handbrake-web handbrakeweb hasura healthchecks hopp hoppscotch-community-edition "
        "hoppscotchcommunityedition huginn huly ideon judge0-ce judge0ce jupyterlab kaneo kestra kibitzr kong "
        "langfuse lazylibrarian leantime libredb-studio libredbstudio limbas livecodes lowdefy lura matchering "
        "mathesar mindwendel minimal-git-server minimalgitserver mylar3 nona octobox olivetin onedev openproject "
        "opik orcaq paca pagure phorge plane pocketbase projeqtor pyload rapidforge redmine request-inbox "
        "requestinbox review-board reviewboard rhodecode rstudio-server rstudioserver rukovoditel saltcorn "
        "scm-manager scmmanager smederee sourcehut sqlpage stackrender stackstorm svix taiga titra tolgee tooljet "
        "trac traduora trailbase traq tuleap tyk webhook-tester webhooktester weblate zentao"
    ),
    "Home Automation": (
        "bluecherry domoticz emqx evcc fhem flowforge fmd-server fmdserver gladys iobroker lha motioneye nodered "
        "onloc openhab openremote pollusensweb secluso sentryshot sip-irrigation-control sipirrigationcontrol "
        "solectrus strix tasmota thingsboard viseron webthings-gateway webthingsgateway zoneminder"
    ),
    "AI": (
        "agenta anythingllm gomodel khoj librechat llm-harbor llmharbor llmkube local-deep-research "
        "localdeepresearch onyx-community-edition onyxcommunityedition openwebui vane"
    ),
    "Networking": (
        "adguardhome algernon apache-http-server apachehttpserver beelzebub blocky bunkerweb canary-tokens "
        "canarytokens cardea engity-s-bifr-st engitysbifrst ferron firezone g3proxy gitproxy go-doxy godoxy "
        "guacamole haproxy imagor imgproxy lighttpd maza-ad-blocking mazaadblocking meshcentral myip myspeed "
        "netalertx nginx nginxproxymanager numa outline-server outlineserver pangolin plugnpin pomerium privoxy "
        "safeline shellhub sish socks5-proxy-server socks5proxyserver speed-test-by-openspeedtest "
        "speedtestbyopenspeedtest speedtesttracker squid sshwifty static-web-server staticwebserver swag "
        "technitium-dns-server technitiumdnsserver termix tinyproxy upsnap uusec-waf uusecwaf vinyl-cache "
        "vinylcache wakupator warpgate zoraxy"
    ),
    "Security": "aliasvault passbolt passit psono teampass",
    "Storage": (
        "015 apaxy archivebox archivesspace bewcloud bichon bitmagnet chibisafe ckan cloudreve clyocloud "
        "collective-access-providence collectiveaccessprovidence copyparty digirecord directory-lister "
        "directorylister elixire eonvelope filegator filerise files-sharing filessharing filestash ganymede "
        "garagehq git-annex gitannex gokapi goploader gos harbor ifm jirafeau kinto mail-archiver mailarchiver "
        "mikochi miniserve omeka-s omekas onionshare open-archiver openarchiver opencloud openssh-sftp-server "
        "opensshsftpserver owncloud peergos picoshare pictshare piler pingvin-share-x pingvinsharex plik "
        "projectsend psitransfer puter pydio quickshare resourcespace s3-orchestrator s3orchestrator safebucket "
        "samba se2eend seaweedfs sharry slcl slink snowshare sync-in syncin tagspaces tiny-file-manager "
        "tinyfilemanager transfer-sh transfersh uguu unison wayback xbackbone zenko-cloudserver zenkocloudserver "
        "zipline zot-oci-registry zotociregistry"
    ),
    "Monitoring": (
        "aptabase countly-community-edition countlycommunityedition d8a-tech d8atech daily-stars-explorer "
        "dailystarsexplorer dietpi dockstarter dreeve dropserver druid eda freedombox glance goaccess goatcounter "
        "gobookmarks hitkeep homebutler homelabos homepage-by-gethomepage homepage-by-tomershvueli "
        "homepagebygethomepage homepagebytomershvueli homer homeserverhq hubleys libreserver linkstack litlyx "
        "littlelink liwan mafl matomo metabase mother-of-all-self-hosting motherofallselfhosting netron nextcloudpi "
        "nirvati offen openmediavault personal-management-system personalmanagementsystem plausible-analytics "
        "plausibleanalytics portkey posthog postiz prisme-analytics prismeanalytics redash rybbit ryot sandstorm "
        "self-host-blocks selfhostblocks socioboard starbase-80 starbase80 startos superset swetrix syncloud tipi "
        "ubos umami websoft9 wikisuite xsrv your-spotify yourspotify yunohost"
    ),
}

ICONS = {name: icon for name, icon, _ in CATEGORIES} | {OTHER: "mdi:dots-horizontal"}
ORDER = [name for name, _, _ in CATEGORIES] + [OTHER]
# The hand-picked apps above win over the list
_BY_APP = {app: name for name, apps in LISTED.items() for app in apps.split()} | {
    app: name for name, _, apps in CATEGORIES for app in apps
}
# A name this short only counts when it's the whole app name ("lms" isn't "lms-anything")
_SHORTEST_PREFIX = 4


def app_category(app: str) -> str:
    """The category of the app named `app`: by its name, or by the known name it starts with, else Other."""
    name = app.strip().lower().replace("_", "-").replace(" ", "-")
    if name in _BY_APP:
        return _BY_APP[name]
    # "paperless-ngx" -> paperless, "jellyfin-2" -> jellyfin: the longest known name followed by a dash
    known = [key for key in _BY_APP if len(key) >= _SHORTEST_PREFIX and name.startswith(f"{key}-")]
    return _BY_APP[max(known, key=len)] if known else OTHER
