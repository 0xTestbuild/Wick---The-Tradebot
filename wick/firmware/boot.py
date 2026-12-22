"""Runs once at power up, before USB is ready.

Wick shows up as one serial port and nothing else: no keyboard, mouse, gamepad or MIDI device exists, so it cannot
type into a game or change its controls. Hold Pause while plugging in for maintenance: the drive and the console appear.
"""
import board
import digitalio
import storage
import supervisor
import usb_cdc
import usb_hid
import usb_midi

pause = digitalio.DigitalInOut(board.D5)
pause.switch_to_input(pull=digitalio.Pull.UP)
maintenance = not pause.value
pause.deinit()

supervisor.set_usb_identification("Wick", "Wick robot")
usb_hid.disable()
usb_midi.disable()
usb_cdc.enable(console=maintenance, data=True)
if not maintenance:
    storage.disable_usb_drive()
