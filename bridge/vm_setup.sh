#!/bin/bash
# Turns an empty Ubuntu VM on Google Cloud into the MQTT broker (Mosquitto) and the bridge.
# Google runs this file as root at every start. Steps that are already done are skipped.
# The passwords are not in here: type them once on the VM with  sudo ovitrap-passwords
set -euo pipefail
META=http://metadata.google.internal/computeMetadata/v1/instance
meta() { curl -sf -H "Metadata-Flavor: Google" "$META/$1"; }
CERTS=/etc/mosquitto/certs
APP=/opt/ovitrap

if ! command -v mosquitto_passwd >/dev/null || [ ! -d $APP/venv ]; then
    apt-get update
    DEBIAN_FRONTEND=noninteractive apt-get install -y mosquitto mosquitto-clients python3-venv openssl
    mkdir -p $APP/bridge
    python3 -m venv $APP/venv
    $APP/venv/bin/pip install --no-cache-dir httpx==0.29.0 paho-mqtt==2.1.0 python-dotenv==1.2.4
fi
id ovitrap >/dev/null 2>&1 || useradd --system --shell /usr/sbin/nologin ovitrap

# Our own certificate, for this VM's address only. The key that signs it is deleted at once, so
# nobody can make another one. 365 days is our choice: longer than the project needs.
if [ ! -f $CERTS/broker.crt ]; then
    ip=$(meta network-interfaces/0/access-configs/0/external-ip)
    work=$(mktemp -d)
    openssl ecparam -name prime256v1 -genkey -noout -out $work/ca.key
    openssl req -x509 -new -key $work/ca.key -days 365 -subj "/CN=Ovitrap Twin broker CA" \
        -addext "keyUsage=critical,keyCertSign,cRLSign" -out $work/ca.crt
    openssl ecparam -name prime256v1 -genkey -noout -out $work/broker.key
    openssl req -new -key $work/broker.key -subj "/CN=ovitrap-broker" -out $work/broker.csr
    printf 'subjectAltName=IP:%s\nbasicConstraints=critical,CA:FALSE\nkeyUsage=critical,digitalSignature\nextendedKeyUsage=serverAuth\nsubjectKeyIdentifier=hash\nauthorityKeyIdentifier=keyid\n' "$ip" > $work/ext
    openssl x509 -req -in $work/broker.csr -CA $work/ca.crt -CAkey $work/ca.key -CAcreateserial \
        -days 365 -extfile $work/ext -out $work/broker.crt
    mkdir -p $CERTS
    install -m 644 $work/ca.crt $CERTS/ca.crt
    install -m 600 -o mosquitto -g mosquitto $work/broker.key $CERTS/broker.key
    install -m 644 $work/broker.crt $CERTS/broker.crt
    rm -rf $work
fi

# Until the real password is typed, a random one that nobody knows keeps the broker closed.
if [ ! -f /etc/mosquitto/ovitrap.passwd ]; then
    mosquitto_passwd -b -c /etc/mosquitto/ovitrap.passwd ovitrap "$(openssl rand -hex 32)"
    chown mosquitto:mosquitto /etc/mosquitto/ovitrap.passwd
    chmod 600 /etc/mosquitto/ovitrap.passwd
fi
cat > /etc/mosquitto/conf.d/ovitrap.conf <<CONF
allow_anonymous false
password_file /etc/mosquitto/ovitrap.passwd
# Not encrypted, so only for the bridge on this VM
listener 1883 127.0.0.1
# Encrypted, for the trap and the server
listener 8883
certfile $CERTS/broker.crt
keyfile $CERTS/broker.key
CONF

meta attributes/bridge-code > $APP/bridge/bridge.py
cat > /etc/systemd/system/ovitrap-bridge.service <<UNIT
[Unit]
Description=Ovitrap Twin: passes messages between Mosquitto and the server
After=network-online.target mosquitto.service
Wants=network-online.target
ConditionPathExists=$APP/.env
[Service]
User=ovitrap
Environment=PYTHONUNBUFFERED=1
ExecStart=$APP/venv/bin/python $APP/bridge/bridge.py --url $(meta attributes/server-url)
Restart=always
RestartSec=5
[Install]
WantedBy=multi-user.target
UNIT

cat > /usr/local/sbin/ovitrap-passwords <<'ASK'
#!/bin/bash
# Asks for the two secrets, and shows neither of them.
set -euo pipefail
ask() {
    read -rsp "$1: " answer; echo
    if [[ ! $answer =~ ^[A-Za-z0-9_-]{16,}$ ]]; then
        echo "Use at least 16 letters, numbers, - or _. Nothing was changed."; exit 1
    fi
}
ask "Broker password (the same as mqtt-password)"; password=$answer
ask "Device key (the same as device-key)"; key=$answer
mosquitto_passwd -b /etc/mosquitto/ovitrap.passwd ovitrap "$password"
umask 077
printf 'MQTT_HOST=127.0.0.1\nMQTT_PORT=1883\nMQTT_USER=ovitrap\nMQTT_PASSWORD=%s\nDEVICE_KEY=%s\n' \
    "$password" "$key" > /opt/ovitrap/.env
chown ovitrap:ovitrap /opt/ovitrap/.env
systemctl restart mosquitto ovitrap-bridge
sleep 3
echo "Broker: $(systemctl is-active mosquitto). Bridge: $(systemctl is-active ovitrap-bridge)."
journalctl -u ovitrap-bridge -n 3 --no-pager -o cat
ASK
chmod 700 /usr/local/sbin/ovitrap-passwords

systemctl daemon-reload
systemctl enable mosquitto ovitrap-bridge
systemctl restart mosquitto
systemctl restart ovitrap-bridge || true
echo "OVITRAP READY. Public certificate of the broker:"
cat $CERTS/ca.crt
