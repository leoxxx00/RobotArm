#!/usr/bin/env python3
"""Serve the bundled controller and coordinate browser and joystick input."""
import argparse
import asyncio
from contextlib import ExitStack
from http import HTTPStatus
import json
import logging
from pathlib import Path
import signal
import threading
from urllib.parse import urlsplit

from websockets.asyncio.server import serve
from websockets.datastructures import MultipleValuesError
from websockets.exceptions import ConnectionClosed
from werkzeug.serving import make_server

import info
from app import HTTP_PORT, app
from joystickControl import open_joystick
from RPIservo import DEFAULT_PLAN, ServoCtrl, ServoOutput

WEBSOCKET_PORT = 8888
WEB_JOG_SECONDS = 2.0
LEGACY_LOGIN = "admin:123456"
LOGIN_RESPONSE = "congratulation, you have connect with server\r\nnow, you can do something else"
JOGS = {
    f"{letter}_{suffix}": (channel, direction)
    for channel, letter in enumerate("ABCDE")
    for suffix, direction in (("add", 1), ("minus", -1))
}
RELEASES = {f"{letter}S": channel for channel, letter in enumerate("ABCDE")}
log = logging.getLogger(__name__)


def check_origin(connection, request):
    """The bundled page and its WebSocket are served on the same host."""
    try:
        origin = request.headers.get("Origin")
        if origin is None:
            return None  # Local scripts may connect without a browser Origin header.
        page = urlsplit(origin)
        socket = urlsplit("//" + request.headers["Host"])
        if page.scheme == "http" and page.hostname == socket.hostname and page.port == HTTP_PORT:
            return None
    except (KeyError, ValueError, MultipleValuesError):
        pass
    return connection.respond(HTTPStatus.FORBIDDEN, "Unexpected controller origin\n")


def dispatch(controller, owner, command):
    if command in JOGS:
        channel, direction = JOGS[command]
        controller.singleServo(channel, direction, 1, owner=owner, duration=WEB_JOG_SECONDS)
    elif command in RELEASES:
        controller.stopWiggle(owner=owner, channel=RELEASES[command])
    elif command == "stop":
        controller.moveThreadingStop()
    elif command in ("cerate_Plan", "create_Plan"):  # The shipped browser uses the typo.
        controller.createNewPlan()
    elif command == "save_pos":
        controller.newPlanAppend()
    elif command == "save_Plan":
        controller.savePlanJson()
    elif command == "plan":
        controller.planThreadingStart(owner=owner)
    elif command == "get_info":
        return [info.get_cpu_tempfunc(), info.get_cpu_use(), info.get_ram_info()]
    else:
        raise ValueError("Unknown command")
    return None


async def handle_client(websocket, controller):
    try:
        try:
            login = await asyncio.wait_for(websocket.recv(), timeout=10)
        except asyncio.TimeoutError:
            await websocket.close(code=1008, reason="Login timed out")
            return
        if login != LEGACY_LOGIN:
            await websocket.close(code=1008, reason="Invalid login")
            return
        await websocket.send(LOGIN_RESPONSE)
        async for message in websocket:
            response = {"status": "ok", "title": "", "data": None}
            try:
                if not isinstance(message, str):
                    raise ValueError("Expected a text command")
                try:
                    command = json.loads(message)
                except json.JSONDecodeError:
                    command = message
                if not isinstance(command, str):
                    raise ValueError("Expected a command string")
                response["data"] = dispatch(controller, websocket, command)
                if command == "get_info":
                    response["title"] = command
            except (ValueError, OSError, RuntimeError) as error:
                response.update(status="error", data=str(error))
                log.warning("Controller command failed: %s", error)
            await websocket.send(json.dumps(response))
    except ConnectionClosed:
        pass
    finally:
        controller.moveThreadingStop(owner=websocket)


def control_from_joystick(controller, stopped):
    owner = object()
    try:
        with ExitStack() as resources:
            joystick = open_joystick(resources)
            previous = None
            right_was_pressed = False
            while not stopped.is_set():
                left, right, motion = joystick.read()
                if left:
                    controller.moveThreadingStop()
                    motion = None
                elif right and not right_was_pressed and motion is None:
                    controller.stopWiggle(owner=owner)
                    controller.planThreadingStart(owner=owner)
                elif motion != previous:
                    if motion is None:
                        controller.stopWiggle(owner=owner)
                    else:
                        channel, direction = motion
                        controller.singleServo(channel, direction, 1, owner=owner)
                previous = motion
                right_was_pressed = right
                stopped.wait(0.05)
    except (OSError, RuntimeError, ImportError, ValueError):
        log.exception("Joystick control stopped")
    finally:
        controller.moveThreadingStop(owner=owner)


async def run_server(plan_path, host):
    loop = asyncio.get_running_loop()
    shutdown = asyncio.Event()
    for sig in (signal.SIGTERM, signal.SIGINT):
        loop.add_signal_handler(sig, shutdown.set)

    with ExitStack() as resources:
        http = make_server(host, HTTP_PORT, app, threaded=True)
        resources.callback(http.server_close)
        output = ServoOutput()
        resources.callback(output.close)
        controller = ServoCtrl(output, plan_path)
        resources.callback(controller.close)

        async def client(websocket):
            await handle_client(websocket, controller)

        async with serve(
            client, host, WEBSOCKET_PORT, process_request=check_origin, start_serving=False,
            max_size=1024, ping_interval=5, ping_timeout=5, close_timeout=1,
        ) as websocket_server:
            controller.moveInit()
            controller.start()
            await websocket_server.start_serving()

            http_thread = threading.Thread(target=http.serve_forever, name="controller-http")
            http_thread.start()
            resources.callback(http_thread.join)
            resources.callback(http.shutdown)
            joystick_stop = threading.Event()
            joystick_thread = threading.Thread(
                target=control_from_joystick, args=(controller, joystick_stop), name="joystick"
            )
            joystick_thread.start()
            resources.callback(joystick_thread.join)
            resources.callback(joystick_stop.set)

            log.info("Controller listening on ports %d (HTTP) and %d (WebSocket)", HTTP_PORT, WEBSOCKET_PORT)
            try:
                await shutdown.wait()
            finally:
                joystick_stop.set()
                controller.close()


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--host", default="0.0.0.0", help="Address for both listeners")
    parser.add_argument("--plan-file", type=Path, default=DEFAULT_PLAN, help="Path to the saved motion plan")
    args = parser.parse_args()
    logging.basicConfig(level=logging.INFO, format="%(levelname)s %(message)s")
    asyncio.run(run_server(args.plan_file, args.host))


if __name__ == "__main__":
    main()
