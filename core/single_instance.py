"""
single_instance.py — Named mutex guard for Windows to ensure only one instance of Migi runs.
"""

import ctypes
import logging

logger = logging.getLogger("migi.single_instance")

ERROR_ALREADY_EXISTS = 183


class SingleInstanceGuard:
    """Ensures Migi runs as a single instance using a Windows kernel named mutex."""

    def __init__(self, mutex_name: str = "Global\\MigiVoiceAssistantSingleInstanceMutex"):
        self.mutex_name = mutex_name
        self._mutex = None
        self._acquired = False

    def is_already_running(self) -> bool:
        """Return True if another instance of Migi holds this named mutex."""
        kernel32 = ctypes.windll.kernel32
        self._mutex = kernel32.CreateMutexW(None, False, self.mutex_name)
        if not self._mutex:
            return False

        last_error = kernel32.GetLastError()
        if last_error == ERROR_ALREADY_EXISTS:
            logger.warning("Single instance guard: another instance of Migi is already running.")
            return True

        self._acquired = True
        return False

    def release(self) -> None:
        """Release mutex on application exit."""
        if self._mutex:
            ctypes.windll.kernel32.CloseHandle(self._mutex)
            self._mutex = None
            self._acquired = False
