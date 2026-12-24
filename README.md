# Ovitrap Twin

A smart mosquito egg trap (ovitrap) with a digital twin. It answers one question: **based on all the readings so far, how is the *Aedes* population around the trap now?**

**Live dashboard: https://ovitrap-twin-admihpeh5q-as.a.run.app**

Anyone can look around. Actions such as Allow, Skip and sending a photo need the staff password. The first page can take a few seconds, because the server sleeps when nobody uses it.

CPC357 IoT Architecture & Smart Applications group project, supporting **UN SDG 11: Sustainable Cities and Communities**.

## The problem

*Aedes* mosquitoes spread dengue. An ovitrap attracts them to lay eggs in its water, so staff can see where they are. But a trap that is visited too late lets the eggs hatch, and then it breeds mosquitoes itself.

Ovitrap Twin watches the trap from a distance, estimates how the mosquito population around it is changing, tells staff when to empty the trap, and empties it by itself if nobody answers.

## How it works

```mermaid
flowchart LR
    trap["Trap 1<br>ESP32 and sensors"] <-->|MQTT, encrypted| broker["Mosquitto broker<br>and bridge<br>Google VM"]
    broker <-->|HTTPS| server["Server and digital twin<br>Cloud Run"]
    phone["Phone<br>camera page"] -->|photo of the stick| server
    server <--> data[("Firestore<br>Cloud Storage")]
    server --> dash["Dashboard"]
    server <-->|alert, Allow| telegram["Telegram"]
```

1. **Measure.** The ESP32 reads water temperature, air temperature, humidity and water level, and sends them every 15 minutes.
2. **Estimate the population.** The digital twin combines past and live weather with the *Aedes* life cycle: egg, larva, pupa and adult. It shows the change over 7 days in percent, never a number of mosquitoes.
3. **Scan the stick.** Staff open the camera page on a phone and point it at the stick in the trap. It takes the photo by itself, and the server counts the eggs.
4. **Warn.** From the egg count and the water temperature, the twin works out when the eggs would hatch. Staff get an alert on the dashboard and in Telegram.
5. **Drain.** Staff press **Allow** and the trap empties itself.
6. **Safety limit.** If nobody answers, the trap drains by itself 1 day before the first pupa could appear. The time depends on the water temperature, about 5 to 9 days. The ESP32 works this out too, so it does not need the internet.

The light on the trap shows its status: green is fine, red needs attention, blue is draining.

### Camera page

Open https://ovitrap-twin-admihpeh5q-as.a.run.app/#/camera on a phone, or use the link on the page of trap 1.

1. Log in as staff and allow the camera.
2. Point at the stick. Show both sides of it, on a plain background. It does not have to be straight.
3. The page tries again until it finds a stick, then shows the egg count and marks every egg it counted. Check the marks.

The scan starts when the trap has water and a clean stick. To scan the same trap again, reload the page. **Take photo** is a backup.

Photograph a real stick or a [printed egg card](docs/egg_cards/egg_cards.pdf), not a screen. The dots of a screen are counted as eggs.

## What is real and what is example data

This is a demo, not a data collection.

| Part | Real or example |
|---|---|
| Trap 1 (USM) | Live. If the real trap is not connected, a program takes its place and is labelled as simulated |
| Traps 2 to 16 | Simulated. They show saved example data |
| Days before the demo, with their egg counts and staff decisions | Example data |
| Past weather of Penang | Weather model estimates from Open-Meteo. The past water temperature is estimated from the air |
| Egg pictures | Printed examples from a public photo set, not eggs from our trap |
| Time | 60 times faster in the demo: 1 second is 1 minute, with a reading every 15 seconds |

## What you need

### Hardware

| Part | Used for |
|---|---|
| NodeMCU-ESP32S board, breadboard, USB cable | Controls the trap |
| DS18B20 waterproof probe, 4.7 kΩ resistor | Water temperature |
| DHT11 | Air temperature and humidity |
| Water level sensor | Dry, normal or too full. Only checks the trap |
| SG90 servo and a soft tube | Lowers the tube to drain the water |
| Red, blue and green LED, three 220 Ω resistors | Status light |
| Clear container, wooden stick, closed drain container | The trap itself |
| Phone with a camera | Scans the stick |

### Software and accounts

| Needed | For |
|---|---|
| Google Cloud account with billing, and the [Google Cloud CLI](https://cloud.google.com/sdk/docs/install) | Cloud Run, Firestore, Cloud Storage, Secret Manager, one small VM |
| [Python](https://www.python.org/downloads/) 3.13 | Loading the weather, tests |
| [PlatformIO](https://platformio.org/install) | Putting the program on the ESP32 |
| Telegram | Phone alerts |
| [Node.js](https://nodejs.org/) 22 | Only to change the dashboard |

### Libraries

| Where | Main libraries | Full list |
|---|---|---|
| Server | FastAPI, OpenCV, NumPy, paho-mqtt, Firestore and Cloud Storage clients | [cloud/requirements.txt](cloud/requirements.txt) |
| Dashboard | React, Vite, Mantine, Leaflet, Recharts | [dashboard/package.json](dashboard/package.json) |
| ESP32 | DallasTemperature, DHT sensor library, ESP32Servo, ArduinoJson, PubSubClient | [firmware/platformio.ini](firmware/platformio.ini) |

## Set up the cloud (once)

Run the commands in PowerShell from the project folder. Replace the words in capitals:

| Word | Meaning |
|---|---|
| `PROJECT` | Google Cloud project ID |
| `NUMBER` | Project number, from `gcloud projects describe PROJECT` |
| `SERVER_URL` | Address that step 4 prints |
| `ADDRESS` | IP address of the broker, from step 5 |

**1. Get the code and sign in**

```
git clone https://github.com/TehCs-Prime/Ovitrap-Twin.git
cd Ovitrap-Twin
py -3.13 -m venv .venv
.venv\Scripts\python.exe -m pip install -r cloud\requirements.txt
copy .env.example .env
gcloud auth login
gcloud config set project PROJECT
gcloud auth application-default login
```

**2. Turn on the services and make the storage**

```
gcloud services enable run.googleapis.com cloudbuild.googleapis.com artifactregistry.googleapis.com firestore.googleapis.com storage.googleapis.com secretmanager.googleapis.com compute.googleapis.com
gcloud firestore databases create --location=asia-southeast1
gcloud storage buckets create gs://PROJECT-photos --location=asia-southeast1 --uniform-bucket-level-access --public-access-prevention
gcloud iam service-accounts create ovitrap-server
gcloud projects add-iam-policy-binding PROJECT --member=serviceAccount:ovitrap-server@PROJECT.iam.gserviceaccount.com --role=roles/datastore.user
gcloud storage buckets add-iam-policy-binding gs://PROJECT-photos --member=serviceAccount:ovitrap-server@PROJECT.iam.gserviceaccount.com --role=roles/storage.objectUser
gcloud projects add-iam-policy-binding PROJECT --member=serviceAccount:NUMBER-compute@developer.gserviceaccount.com --role=roles/run.builder
```

**3. Save the secrets.** Write `/newbot` to `@BotFather` in Telegram to get a bot token. Then make these four secrets in the web console, under Secret Manager:

| Secret | What to put in |
|---|---|
| `device-key` | At least 16 letters and numbers of your own |
| `mqtt-password` | A different one, also at least 16 |
| `staff-password` | The password for staff |
| `telegram-token` | The bot token |

Let the server read them:

```
foreach ($s in "device-key","mqtt-password","staff-password","telegram-token") { gcloud secrets add-iam-policy-binding $s --member=serviceAccount:ovitrap-server@PROJECT.iam.gserviceaccount.com --role=roles/secretmanager.secretAccessor }
```

**4. Put the server online**

```
gcloud run deploy ovitrap-twin --source cloud --region asia-southeast1 --allow-unauthenticated --min-instances 0 --max-instances 1 --memory 1Gi --service-account ovitrap-server@PROJECT.iam.gserviceaccount.com --set-env-vars "STORAGE=gcp,GCP_PROJECT=PROJECT,PHOTO_BUCKET=PROJECT-photos,DEMO_MODE=true" --set-secrets "DEVICE_KEY=device-key:latest,STAFF_PASSWORD=staff-password:latest"
```

**5. Make the MQTT broker.** One small VM runs Mosquitto and the bridge. The first command makes its address and the second one shows it. The VM sets itself up in about 3 minutes.

```
gcloud compute addresses create ovitrap-broker --region us-central1
gcloud compute addresses describe ovitrap-broker --region us-central1 --format="value(address)"
gcloud compute firewall-rules create allow-mqtt-tls-8883 --allow tcp:8883 --target-tags ovitrap-broker
gcloud compute instances create ovitrap-broker --zone us-central1-a --machine-type e2-micro --image-family ubuntu-2604-lts-amd64 --image-project ubuntu-os-cloud --boot-disk-size 10GB --boot-disk-type pd-standard --address ADDRESS --tags ovitrap-broker --no-service-account --no-scopes --metadata "server-url=SERVER_URL" --metadata-from-file "startup-script=bridge/vm_setup.sh,bridge-code=bridge/bridge.py"
```

- **Passwords:** press SSH next to the VM in the web console and run `sudo ovitrap-passwords`. It asks for `mqtt-password` and `device-key`.
- **Certificate:** the VM makes its own, valid for 1 year. The public part is at the end of its serial port output. Copy it into `cloud/app/broker_ca.pem` and `firmware/include/broker_ca.h`.

**6. Connect the server to the broker and Telegram**

```
gcloud run deploy ovitrap-twin --source cloud --region asia-southeast1 --update-env-vars "MQTT_HOST=ADDRESS,MQTT_PORT=8883,MQTT_USER=ovitrap,PUBLIC_URL=SERVER_URL" --update-secrets "MQTT_PASSWORD=mqtt-password:latest,TELEGRAM_BOT_TOKEN=telegram-token:latest"
```

Send the bot any message, and it answers with your chat ID. In the web console, add the setting `TELEGRAM_CHATS` to the Cloud Run service with this ID. Separate several IDs with commas. Only these chats get alerts and may press Allow or Wait.

**7. After a change in the code**, this puts the new version online and keeps all settings:

```
gcloud run deploy ovitrap-twin --source cloud --region asia-southeast1
```

If you changed the dashboard, first run `npm ci` and `npm run build` in the `dashboard` folder.

## Set up the trap (once)

> The program has been compiled and tested in a simulator, but not yet on the real board.

1. **Wire the parts** with the USB cable unplugged. The [wiring guide](docs/wiring/wiring_guide.pdf) shows each step.

   ![Wiring diagram](docs/wiring/wiring_diagram.png)

   | Part | ESP32 pin |
   |---|---|
   | DS18B20 data | GPIO 4, with 4.7 kΩ to 3.3 V |
   | DHT11 data | GPIO 27 |
   | Water level signal / power | GPIO 34 / GPIO 25 |
   | Servo signal | GPIO 13. Its power comes from 5 V |
   | Red / blue / green LED | GPIO 18 / 19 / 21, with 220 Ω each |

2. **Copy** `firmware/include/secrets.example.h` to `firmware/include/secrets.h`. Fill in the Wi-Fi name and password (2.4 GHz only), the broker's address and `mqtt-password`. Git ignores this file.
3. **Put the program on the board** and watch its messages:

   ```
   cd firmware
   pio run -e trap -t upload
   pio device monitor
   ```

   | Message | Meaning |
   |---|---|
   | `No Wi-Fi` | Wrong Wi-Fi name or password |
   | `Broker problem -2` | Wrong broker address, or the VM is off |
   | `Broker problem 4` or `5` | Wrong broker password |
   | `No answer from the server yet` | The bridge or the server does not answer |

4. **Set the water levels.** The limits are placeholders until they are measured on the real sensor: `DRY_BELOW` in `firmware/src/main.cpp`, and `LEVEL_DRY_BELOW` (the same value) and `LEVEL_FLOODED_ABOVE` as settings of the Cloud Run service. Check the servo positions `TUBE_UP` and `TUBE_DOWN` too.

## Start before every demo

**Load the weather first, then start trap 1.**

1. Unplug trap 1.
2. Load the newest weather, in PowerShell from the project folder. It takes about 1 minute. It also restarts trap 1, so never run it during a demo.

   ```
   $env:STORAGE="gcp"; $env:GCP_PROJECT="PROJECT"; $env:PHOTO_BUCKET="PROJECT-photos"
   .venv\Scripts\python.exe load_past_weather.py
   ```

3. Put water and a clean stick in trap 1, and plug it in.
4. Open the [dashboard](https://ovitrap-twin-admihpeh5q-as.a.run.app). If it was already open, wait 5 minutes for the new weather. Check that trap 1 is green.
5. Open the [camera page](https://ovitrap-twin-admihpeh5q-as.a.run.app/#/camera) on the phone, log in, and keep the egg cards ready.

**Skip** on the page of trap 1 jumps to the next alert, so nobody has to wait for the eggs to grow.

**If the real trap fails**, a program can take its place. Put the broker's `MQTT_HOST`, `MQTT_PORT=8883`, `MQTT_USER` and `MQTT_PASSWORD` in `.env`, then run:

```
.venv\Scripts\python.exe fake_trap\fake_trap.py --mqtt
```

## Tests

```
.venv\Scripts\python.exe -m pytest
cd firmware
pio test -e laptop
```

The first command tests the server, the twin and the egg counter. The last one tests the rules of the ESP32 without a board. It needs a C++ compiler.

## Folders

| Folder | What is inside |
|---|---|
| `cloud/` | Server, digital twin, egg counter and their tests |
| `dashboard/` | Source of the dashboard and the camera page |
| `bridge/` | Bridge between MQTT and the server, and the setup of the VM |
| `firmware/` | Program for the ESP32 |
| `fake_trap/` | Backup for trap 1, and the example data of traps 2 to 16 |
| `evaluation/` | Tests of the egg counter and of the population limit |
| `docs/` | Wiring and egg cards |

## Limits

- **The egg counter makes mistakes.** On 100 test photos it was wrong by 11.3 eggs on average, against 17.6 when always guessing the same number. For half of the photos it was wrong by 3 eggs or less. With more than 50 eggs it counts far too few. The four egg cards were chosen because they are read well, so they do not show how accurate it is.
- **The population was not checked against real mosquito numbers.** The formulas come mostly from laboratory studies.
- **Rain is not measured**, so new breeding places after rain are missed.
- **Eggs can survive drying.** After draining, staff must still take out the stick.

## Sources

- Egg photos: Andreo et al. (2022), [Sample dataset: ovitrap sticks pictures and observed egg count](https://doi.org/10.5281/zenodo.6962536), CC BY 4.0
- Weather: [Open-Meteo](https://open-meteo.com/), CC BY 4.0
- Growth of eggs, larvae and pupae: [Valdez et al. 2017](https://arxiv.org/abs/1711.07164)
- Survival, adult life and egg laying: [Mordecai et al. 2017](https://doi.org/10.1371/journal.pntd.0005568)
- Humidity and adult deaths: [Schmidt et al. 2018](https://doi.org/10.1186/s13071-018-2808-6)
- Adding up growth over time: [Magori et al. 2009](https://doi.org/10.1371/journal.pntd.0000508)

## Licence

Our code: [MIT](LICENSE). The egg photos and the weather data keep their own licences.
