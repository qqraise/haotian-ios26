#!/usr/bin/env python3
"""Patch the generated haotian package for the dual-sink serial log.

Run after tools/fork-haotian.py.  The optional argument is the Mu-Silicium repo root
(default: current directory).  Kept as a script rather than an inline heredoc because
haotian.dsc needs the literal text `$(TARGET)`, which a shell would try to expand.

Besides wiring the DSC library/component entries, this also places UsbCdcAcmDxe in
DXE.inc and keeps its ordering comment consistent with the final two-protocol depex.
"""
import io
import sys
from pathlib import Path

ROOT = Path(sys.argv[1] if len(sys.argv) > 1 else ".").resolve()
DSC = ROOT / "Platforms/Xiaomi/haotianPkg/haotian.dsc"
DXE = ROOT / "Platforms/Xiaomi/haotianPkg/Include/DXE.inc"

LIB_OLD = """  #
  # QCOM Libraries
  #
  ConfigurationMapLib|haotianPkg/Library/ConfigurationMapLib/ConfigurationMapLib.inf
"""

LIB_NEW = """  #
  # QCOM Libraries
  #
  ConfigurationMapLib|haotianPkg/Library/ConfigurationMapLib/ConfigurationMapLib.inf

  #
  # Dual-sink serial log: panel (upstream FrameBufferSerialPortLib, unchanged) + USB CDC-ACM.
  #
  # SiliciumPkg.dsc.inc picks SerialPortLib by TARGET and would give DEBUG the plain
  # framebuffer library.  Overriding here routes every DEBUG() byte through the wrapper, which
  # keeps the panel output identical and additionally buffers it for UsbCdcAcmDxe to drain.
  #
  # Only DEBUG: a RELEASE image must not carry a debug gadget, and the Null sink is what keeps
  # it quiet.
  #
!if $(TARGET) == DEBUG
  SerialPortLib|haotianPkg/Library/DualSerialPortLib/DualSerialPortLib.inf
  FrameBufferSerialPortLibImpl|haotianPkg/Library/DualSerialPortLib/FrameBufferSerialPortLibImpl.inf
!endif
"""

COMP_OLD = """[Components]
"""

COMP_NEW = """[Components]
  #
  # Drains the DualSerialPortLib ring out over a CDC-ACM gadget.  Produces no log of its own;
  # it only moves bytes the library already buffered.  The DXE dependency below, rather than
  # this file position, is what orders it after the Qualcomm USB controller initialization.
  #
  haotianPkg/Drivers/UsbCdcAcmDxe/UsbCdcAcmDxe.inf

"""

COMP_STALE = """  #
  # Drains the DualSerialPortLib ring out over a CDC-ACM gadget.  Produces no log of its own;
  # it only moves bytes the library already buffered.  Placed first so it runs as early in DXE
  # as the USB stack allows -- the sooner it is up, the less of the boot log is still waiting
  # in the ring for a host to attach.
  #
  haotianPkg/Drivers/UsbCdcAcmDxe/UsbCdcAcmDxe.inf
"""

COMP_CURRENT = """  #
  # Drains the DualSerialPortLib ring out over a CDC-ACM gadget.  Produces no log of its own;
  # it only moves bytes the library already buffered.  The DXE dependency below, rather than
  # this file position, is what orders it after the Qualcomm USB controller initialization.
  #
  haotianPkg/Drivers/UsbCdcAcmDxe/UsbCdcAcmDxe.inf
"""

DXE_OLD = """  INF Binaries/haotian/QcomPkg/Drivers/UsbConfigDxe/UsbConfigDxe.inf
  INF Binaries/haotian/QcomPkg/Drivers/UsbInitDxe/UsbInitDxe.inf
"""

DXE_SPACING_OLD = """  INF Binaries/haotian/QcomPkg/Drivers/UsbDeviceDxe/UsbDeviceDxe.inf
  INF Binaries/haotian/QcomPkg/Drivers/UsbConfigDxe/UsbConfigDxe.inf
"""

DXE_SPACING_NEW = """  INF Binaries/haotian/QcomPkg/Drivers/UsbDeviceDxe/UsbDeviceDxe.inf

  INF Binaries/haotian/QcomPkg/Drivers/UsbConfigDxe/UsbConfigDxe.inf
"""

DXE_NEW = """  INF Binaries/haotian/QcomPkg/Drivers/UsbConfigDxe/UsbConfigDxe.inf
  INF Binaries/haotian/QcomPkg/Drivers/UsbInitDxe/UsbInitDxe.inf

  # Drains the DualSerialPortLib ring out over a CDC-ACM gadget.
  #
  # The driver depexes on both gEfiUsbDeviceProtocolGuid and gQcomUsbConfigProtocolGuid.
  # UsbConfigDxe installs the latter, so the dependency keeps this driver behind the
  # UsbfnDwc3Dxe -> UsbDeviceDxe -> UsbConfigDxe -> UsbInitDxe controller-start chain even
  # though DXE does not guarantee FDF file order.
  INF haotianPkg/Drivers/UsbCdcAcmDxe/UsbCdcAcmDxe.inf
"""

DXE_STALE = """  # Drains the DualSerialPortLib ring out over a CDC-ACM gadget.
  #
  # Placement matters more than it looks.  The Qualcomm chain is
  #   UsbfnDwc3Dxe -> UsbDeviceDxe -> UsbConfigDxe -> UsbInitDxe
  # where UsbInitDxe is what actually calls UsbInitStartController (clocks, PHY, mode).
  # This driver only depexes on gEfiUsbDeviceProtocolGuid, which UsbDeviceDxe installs, so
  # sitting right after UsbDeviceDxe made it run BEFORE the controller was started -- Start()
  # then failed and the DWC3 was left claimed with nothing driving it, which is why the phone
  # dropped off USB entirely instead of enumerating.  Placing it after UsbInitDxe keeps the
  # whole chain ahead of it.
  INF haotianPkg/Drivers/UsbCdcAcmDxe/UsbCdcAcmDxe.inf
"""

DXE_CURRENT = """  # Drains the DualSerialPortLib ring out over a CDC-ACM gadget.
  #
  # The driver depexes on both gEfiUsbDeviceProtocolGuid and gQcomUsbConfigProtocolGuid.
  # UsbConfigDxe installs the latter, so the dependency keeps this driver behind the
  # UsbfnDwc3Dxe -> UsbDeviceDxe -> UsbConfigDxe -> UsbInitDxe controller-start chain even
  # though DXE does not guarantee FDF file order.
  INF haotianPkg/Drivers/UsbCdcAcmDxe/UsbCdcAcmDxe.inf
"""


def patch_text(path, replacements):
    text = io.open(path, encoding="utf-8").read()
    changed = False
    for old, new, label in replacements:
        if old in text:
            text = text.replace(old, new, 1)
            changed = True
            print(f"patched: {label}")
    if changed:
        io.open(path, "w", encoding="utf-8").write(text)
    return changed


def main():
    if not DSC.is_file() or not DXE.is_file():
        print(f"ERROR: generated haotian package not found under {ROOT}")
        return 1

    dsc = io.open(DSC, encoding="utf-8").read()
    dsc_replacements = []
    if "DualSerialPortLib.inf" not in dsc:
        dsc_replacements.append((LIB_OLD, LIB_NEW, "DSC dual-sink libraries"))
        dsc_replacements.append((COMP_OLD, COMP_NEW, "DSC CDC-ACM component"))
    elif COMP_STALE in dsc:
        dsc_replacements.append((COMP_STALE, COMP_CURRENT, "DSC stale ordering comment"))
    patch_text(DSC, dsc_replacements)

    dxe = io.open(DXE, encoding="utf-8").read()
    dxe_replacements = []
    if DXE_STALE in dxe:
        dxe_replacements.append((DXE_STALE, DXE_CURRENT, "DXE stale ordering comment"))
    elif "UsbCdcAcmDxe.inf" not in dxe:
        if DXE_OLD not in dxe:
            print("ERROR: DXE.inc USB anchor not found")
            return 1
        dxe_replacements.append((DXE_OLD, DXE_NEW, "DXE CDC-ACM component"))
    if DXE_SPACING_OLD in dxe:
        dxe_replacements.append((DXE_SPACING_OLD, DXE_SPACING_NEW, "DXE USB spacing"))
    patch_text(DXE, dxe_replacements)

    print("serial patch complete")
    return 0


if __name__ == "__main__":
    sys.exit(main())
