#!/usr/bin/env sh
DEBUG=${DEBUG:-false}
[ "$DEBUG" = true ] && set -x

DIR="$(dirname "$0")"
DASH_PNG="$DIR/dash.png"
FETCH_DASHBOARD_CMD="$DIR/local/fetch-dashboard.sh"
LOW_BATTERY_CMD="$DIR/local/low-battery.sh"

REFRESH_SCHEDULE=${REFRESH_SCHEDULE:-"5,35 * * * *"}
FULL_DISPLAY_REFRESH_RATE=${FULL_DISPLAY_REFRESH_RATE:-6}
SLEEP_SCREEN_INTERVAL=${SLEEP_SCREEN_INTERVAL:-3600}
STOP_FRAMEWORK=${STOP_FRAMEWORK:-false}
RTC=/sys/devices/platform/mxc_rtc.0/wakeup_enable

LOW_BATTERY_REPORTING=${LOW_BATTERY_REPORTING:-false}
LOW_BATTERY_THRESHOLD_PERCENT=${LOW_BATTERY_THRESHOLD_PERCENT:-10}

num_refresh=0

draw_image() {
  img_path=$1
  full_refresh=$2

  if command -v fbink >/dev/null 2>&1; then
    if [ "$full_refresh" = true ]; then
      fbink -c -f -g file="$img_path"
    else
      fbink -c -g file="$img_path"
    fi
  else
    if [ "$full_refresh" = true ]; then
      /usr/sbin/eips -f -g "$img_path"
    else
      /usr/sbin/eips -g "$img_path"
    fi
  fi
}

init() {
  if [ -z "$TIMEZONE" ] || [ -z "$REFRESH_SCHEDULE" ]; then
    echo "Missing required configuration."
    echo "Timezone: ${TIMEZONE:-(not set)}."
    echo "Schedule: ${REFRESH_SCHEDULE:-(not set)}."
    exit 1
  fi

  echo "Starting dashboard with $REFRESH_SCHEDULE refresh ($TIMEZONE)..."

  if [ "$STOP_FRAMEWORK" = true ]; then
    /etc/init.d/framework stop
    initctl stop webreader >/dev/null 2>&1
  fi

  echo powersave >/sys/devices/system/cpu/cpu0/cpufreq/scaling_governor
  lipc-set-prop com.lab126.powerd preventScreenSaver 1
}

prepare_sleep() {
  echo "Preparing sleep"
  draw_image "$DIR/sleeping.png" true
  sleep 2
  num_refresh=$FULL_DISPLAY_REFRESH_RATE
}

refresh_dashboard() {
  echo "Refreshing dashboard"
  "$DIR/wait-for-wifi.sh" "$WIFI_TEST_IP"

  "$FETCH_DASHBOARD_CMD" "$DASH_PNG"
  fetch_status=$?

  if [ "$fetch_status" -ne 0 ]; then
    echo "Not updating screen, fetch-dashboard returned $fetch_status"
    return 1
  fi

  if [ "$num_refresh" -ge "$FULL_DISPLAY_REFRESH_RATE" ]; then
    num_refresh=0
    echo "Full screen refresh"
    draw_image "$DASH_PNG" true
  else
    echo "Partial screen refresh"
    draw_image "$DASH_PNG" false
  fi

  num_refresh=$((num_refresh + 1))
}

log_battery_stats() {
  battery_level=$(gasgauge-info -c)
  echo "$(date) Battery level: $battery_level."

  if [ "$LOW_BATTERY_REPORTING" = true ]; then
    battery_level_numeric=${battery_level%?}
    if [ "$battery_level_numeric" -le "$LOW_BATTERY_THRESHOLD_PERCENT" ]; then
      "$LOW_BATTERY_CMD" "$battery_level_numeric"
    fi
  fi
}

rtc_sleep() {
  duration=$1

  if [ "$DEBUG" = true ]; then
    sleep "$duration"
  elif [ -e "$RTC" ]; then
    [ "$(cat "$RTC")" -eq 0 ] && printf '%s' "$duration" >"$RTC"
    echo "mem" >/sys/power/state
  elif [ -e /dev/rtc1 ]; then
    rtcwake -d /dev/rtc1 -m no -s "$duration"
    echo "mem" >/sys/power/state
  elif [ -e /dev/rtc0 ]; then
    rtcwake -d /dev/rtc0 -m no -s "$duration"
    echo "mem" >/sys/power/state
  fi
}

main_loop() {
  while true; do
    log_battery_stats

    next_wakeup_secs=$("$DIR/next-wakeup" --schedule="$REFRESH_SCHEDULE" --timezone="$TIMEZONE")

    if [ "$next_wakeup_secs" -gt "$SLEEP_SCREEN_INTERVAL" ]; then
      action="sleep"
      prepare_sleep
    else
      action="suspend"
      refresh_dashboard
    fi

    sleep 10
    echo "Going to $action, next wakeup in ${next_wakeup_secs}s"
    rtc_sleep "$next_wakeup_secs"
  done
}

init
main_loop
