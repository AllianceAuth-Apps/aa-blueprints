<div align="center">

<h1>Blueprints</h1>

[![release](https://img.shields.io/pypi/v/aa-blueprints?label=release)](https://pypi.org/project/aa-blueprints/)
[![python](https://img.shields.io/pypi/pyversions/aa-blueprints)](https://pypi.org/project/aa-blueprints/)
[![alliance auth](https://img.shields.io/badge/alliance_auth-4.x_%7C_5.x-blue)](https://gitlab.com/allianceauth/allianceauth)
[![CI/CD](https://github.com/AllianceAuth-Apps/aa-blueprints/actions/workflows/ci-cd.yaml/badge.svg)](https://github.com/AllianceAuth-Apps/aa-blueprints/actions/workflows/ci-cd.yaml)
[![codecov](https://codecov.io/github/AllianceAuth-Apps/aa-blueprints/graph/badge.svg?token=oqzLcXHOmT)](https://codecov.io/github/AllianceAuth-Apps/aa-blueprints)

Share your organization's blueprints with its members.<br>
Built for Alliance Auth.

**[Installation](#installation)** · **[Discord](https://discord.gg/zmh52wnfvM)**

<img src="https://raw.githubusercontent.com/AllianceAuth-Apps/aa-blueprints/main/assets/library.png" width="700" alt="Blueprint library">
<br><br>

</div>

## Features

- **Blueprint library**: Browse and filter all shared blueprints in one place
- **Copy requests**: Request copies of blueprints, and manage the requests from others
- **Corporation and personal blueprints**: Add the blueprints of your corporation, or share your own with your corporation
- **Blueprint usage**: See which blueprints are currently in use for industry jobs
- **Notifications**: Get notified about new requests and status changes
- **Access control**: Decide who can see the blueprints of the whole alliance, their locations and the details of industry jobs
- **Multilingual**: English · Deutsch · Español · Français · Русский · 日本語 · 한국어 · 简体中文

> [!NOTE]
> Blueprints is an app for [Alliance Auth](https://gitlab.com/allianceauth/allianceauth), the popular community platform for managing EVE Online groups. You need a running Alliance Auth installation to use it.

Create a request | My requests
:--: | :--:
[![Create a request](https://raw.githubusercontent.com/AllianceAuth-Apps/aa-blueprints/main/assets/create_request.png)](https://raw.githubusercontent.com/AllianceAuth-Apps/aa-blueprints/main/assets/create_request.png) | [![My requests](https://raw.githubusercontent.com/AllianceAuth-Apps/aa-blueprints/main/assets/my_requests.png)](https://raw.githubusercontent.com/AllianceAuth-Apps/aa-blueprints/main/assets/my_requests.png)
**Open requests** | **Current job**
[![Open requests](https://raw.githubusercontent.com/AllianceAuth-Apps/aa-blueprints/main/assets/open_requests.png)](https://raw.githubusercontent.com/AllianceAuth-Apps/aa-blueprints/main/assets/open_requests.png) | [![Current job](https://raw.githubusercontent.com/AllianceAuth-Apps/aa-blueprints/main/assets/blueprint_details.png)](https://raw.githubusercontent.com/AllianceAuth-Apps/aa-blueprints/main/assets/blueprint_details.png)
**Manage blueprints** |
[![Manage blueprints](https://raw.githubusercontent.com/AllianceAuth-Apps/aa-blueprints/main/assets/manage_blueprints.png)](https://raw.githubusercontent.com/AllianceAuth-Apps/aa-blueprints/main/assets/manage_blueprints.png) |

*All characters, corporations and blueprints shown are fake.*

### Related apps

- [Discord Notify](https://github.com/AllianceAuth-Apps/aa-discordnotify): Forward notifications to users on Discord as DMs, e.g. about new requests

## Installation

### Step 1 - Check prerequisites

Blueprints needs the app [django-eveuniverse](https://github.com/AllianceAuth-Apps/django-eveuniverse) to function. Please make sure it is installed before continuing.

### Step 2 - Install app

Make sure you are in the virtual environment (venv) of your Alliance Auth installation. Then install the newest release from PyPI:

```bash
pip install aa-blueprints
```

### Step 3 - Update EVE Online app

Add these scopes to the EVE Online app that your Alliance Auth installation uses for authentication:

```text
esi-assets.read_assets.v1
esi-assets.read_corporation_assets.v1
esi-characters.read_blueprints.v1
esi-corporations.read_blueprints.v1
esi-industry.read_character_jobs.v1
esi-industry.read_corporation_jobs.v1
esi-universe.read_structures.v1
```

### Step 4 - Configure settings

Add `'blueprints'` to `INSTALLED_APPS`.

Add the following lines to your `local.py` to enable the periodic tasks:

```python
CELERYBEAT_SCHEDULE["blueprints_update_all_blueprints"] = {
    "task": "blueprints.tasks.update_all_blueprints",
    "schedule": 10800,  # 3 hours
}
CELERYBEAT_SCHEDULE["blueprints_update_all_industry_jobs"] = {
    "task": "blueprints.tasks.update_all_industry_jobs",
    "schedule": 3600,  # 1 hour
}
CELERYBEAT_SCHEDULE["blueprints_update_all_locations"] = {
    "task": "blueprints.tasks.update_all_locations",
    "schedule": 43200,  # 12 hours
}
```

You can add additional settings if you want to change any defaults. See [Settings](#settings) for the full list.

### Step 5 - Finalize installation

Run migrations & copy static files:

```bash
python manage.py migrate
python manage.py collectstatic --noinput
```

Restart your supervisor services for Auth.

### Step 6 - Load EVE Online data

Load the blueprint types from ESI:

```bash
python manage.py blueprints_load_types
```

### Step 7 - Set up permissions

Give your users access to the app. See [Permissions](#permissions) for details.

### Step 8 - Add blueprints

Finally, open the app and add your first blueprints with the buttons in the top right corner:

- **Add Corporation Blueprints**: Select a character that is a director of the corporation
- **Add My Blueprints**: Select the character whose blueprints you want to share

The app then starts to fetch the blueprints. Wait a few minutes and reload the page to see the result.

Congratulations! You are now ready to use Blueprints!

## Updating

```bash
pip install -U aa-blueprints

python manage.py migrate

python manage.py collectstatic --noinput
```

Finally restart your AA supervisor services.

If you are updating from a version before 1.0.0, please follow the [upgrade guide](https://github.com/AllianceAuth-Apps/aa-blueprints/blob/main/UPGRADING.md) instead.

## Permissions

Name | Purpose | Code
-- | -- | --
Can access this app | Access the app and view the blueprints of your own corporations and their members. Everyone who should use the app needs this permission, e.g. the Member state. | `blueprints.basic_access`
Can add corporate blueprint owners | Add the blueprints of a corporation. Should only be given to directors and CEOs. | `blueprints.add_corporate_blueprint_owner`
Can add personal blueprint owners | Add your own blueprints | `blueprints.add_personal_blueprint_owner`
Can request blueprints | Request copies of blueprints | `blueprints.request_blueprints`
Can review and accept blueprint requests | Handle requests for the blueprints of your corporations and for your own blueprints | `blueprints.manage_requests`
Can view alliance's blueprints | View the blueprints of all corporations in your alliance and their members | `blueprints.view_alliance_blueprints`
Can view details about running industry jobs | View the details of the current job for all blueprints you can see, e.g. who installed it. Without it, you only see that a blueprint is in use. | `blueprints.view_industry_jobs`
Can view the location of all blueprints | View where the blueprints are stored, and filter the library by location | `blueprints.view_blueprint_locations`

## Settings

You can change these settings by adding them to your `local.py`. All settings are optional.

Name | Description | Default
-- | -- | --
`BLUEPRINTS_ADMIN_NOTIFICATIONS_ENABLED` | Whether admins are notified when someone adds the blueprints of a corporation or character. | `True`
`BLUEPRINTS_DEFAULT_PAGE_LENGTH` | Default number of blueprints per page in the library. Must be one of the options shown in the app: `10`, `25`, `50` or `100`. | `10`
`BLUEPRINTS_LIST_ICON_OUTPUT_SIZE` | Size of the blueprint icons in pixels. | `32`
`BLUEPRINTS_LOCATION_STALE_HOURS` | Hours until a known location is updated again, e.g. to get the new name of a structure. | `24`
`BLUEPRINTS_PAGING_ENABLED` | Whether the library is split into pages. | `True`
`BLUEPRINTS_TASKS_TIME_LIMIT` | Maximum runtime of a task in seconds. Prevents tasks from piling up during outages. | `7200`

## Management Commands

Name | Description
-- | --
`blueprints_load_types` | Load the blueprint types from ESI. Needed once during the installation.
`blueprints_update_all` | Update all blueprints and locations now, without waiting for the periodic tasks.

## Support & Contribution

For bugs and feature requests, please open an [issue](https://github.com/AllianceAuth-Apps/aa-blueprints/issues). For questions, join our [Discord](https://discord.gg/zmh52wnfvM) server.

Contributions are welcome! Please discuss your idea on Discord first.

## Credits

Many thanks to [Rebecca Claire Murphy](https://gitlab.com/rcmurphy) (aka Myrhea) for creating this app.

The icons for characters and corporations are from [Material Design Icons](https://pictogrammers.com/library/mdi/) by Pictogrammers (Apache 2.0).

"EVE", "EVE Online", "CCP", and all related logos and images are trademarks or registered trademarks of CCP hf.
