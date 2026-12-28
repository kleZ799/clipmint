"""CUDA libraries are found wherever NVIDIA or pip put them, and used or explained.

Windows is faked throughout, folders and loader both, so these run anywhere.
"""
import ctypes
import os
import sys
import tempfile
import types
import unittest
from unittest import mock

from shorts_generator import accel, cuda

CUBLAS_SET = ("cublas64_12.dll", "cublasLt64_12.dll")
CUDNN_SET = ("cudnn64_9.dll", "cudnn_ops64_9.dll", "cudnn_cnn64_9.dll",
             "cudnn_engines_precompiled64_9.dll")
NEW, OLD = "4.8.2", "4.6.2"     # an engine without cuDNN, and one that needs it


def windows_error(code):
    e = OSError("the loader said no")
    e.winerror = code
    return e


class CudaTests(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.root = os.path.realpath(tmp.name)
        self.toolkits = os.path.join(self.root, "NVIDIA GPU Computing Toolkit", "CUDA")
        self.refuse = {}        # folder -> the error loading from it raises
        self.opened = []
        self.registered = []

        def win_dll(path, *_, **__):
            if os.path.dirname(path) in self.refuse:
                raise self.refuse[os.path.dirname(path)]
            self.opened.append(path)
            return object()

        def add_dll_directory(folder):
            self.registered.append(folder)
            return mock.Mock()

        for p in (
                mock.patch.object(cuda, "WINDOWS", True),
                mock.patch.object(cuda, "_loaded", {}),
                mock.patch.object(cuda, "_registered", {}),
                mock.patch.object(sys, "executable", os.path.join(self.root, "app", "ClipMint.exe")),
                mock.patch.object(ctypes, "WinDLL", win_dll, create=True),
                mock.patch.object(os, "add_dll_directory", add_dll_directory, create=True),
                mock.patch.dict(sys.modules, {"nvidia": None}),
                mock.patch.dict(os.environ, {"ProgramFiles": self.root}, clear=True)):
            p.start()
            self.addCleanup(p.stop)

    def put(self, *where, files=CUBLAS_SET):
        folder = os.path.join(self.root, *where)
        os.makedirs(folder, exist_ok=True)
        for name in files:
            open(os.path.join(folder, name), "wb").close()
        return folder

    def assertUses(self, folder, engine=NEW):
        self.assertEqual(cuda.problem(engine), "")
        self.assertIn(os.path.join(folder, "cublas64_12.dll"), self.opened)

    # --- where they are found

    def test_pip_packages(self):
        folder = self.put("site", "nvidia", "cublas", "bin")
        package = types.SimpleNamespace(__path__=[os.path.join(self.root, "site", "nvidia")])
        with mock.patch.dict(sys.modules, {"nvidia": package}):
            self.assertUses(folder)

    def test_a_build_that_bundles_them(self):
        folder = self.put("_MEI1", "nvidia", "cublas", "bin")
        with mock.patch.object(sys, "_MEIPASS", os.path.join(self.root, "_MEI1"), create=True):
            self.assertUses(folder)

    def test_the_toolkit_with_no_environment_at_all(self):
        # An app started from an Explorer older than the install sees no PATH
        # and no CUDA_PATH.
        self.put(self.toolkits, "v12.8", "bin")
        self.assertUses(self.put(self.toolkits, "v12.10", "bin"))

    def test_an_installation_somewhere_else(self):
        for key in ("CUDA_PATH", "CUDA_PATH_V12_4"):
            with self.subTest(key), mock.patch.dict(
                    os.environ, {key: os.path.join(self.root, key)}):
                cuda._loaded.clear()
                self.assertUses(self.put(key, "bin"))

    def test_a_chosen_folder_wins(self):
        self.put(self.toolkits, "v12.8", "bin")
        with mock.patch.dict(os.environ, {"CUDA_DLL_DIR": self.put("mine")}):
            self.assertUses(os.path.join(self.root, "mine"))

    def test_path_and_the_folder_of_the_exe(self):
        with mock.patch.dict(os.environ, {"PATH": os.pathsep.join(
                ["", "relative", os.path.join(self.root, "gone"), self.put("on path")])}):
            self.assertUses(os.path.join(self.root, "on path"))
        cuda._loaded.clear()
        self.assertUses(self.put("app"))

    def test_a_newer_toolkit_beside_it_is_no_problem(self):
        self.put(self.toolkits, "v13.0", "bin", files=("cublas64_13.dll",))
        self.assertUses(self.put(self.toolkits, "v12.8", "bin"))

    def test_folder_handles_are_kept(self):
        folder = self.put(self.toolkits, "v12.8", "bin")
        cuda.problem(NEW)
        cuda.problem(NEW)
        self.assertEqual(self.registered, [folder])
        cuda._registered[folder].close.assert_not_called()

    def test_a_folder_that_cannot_be_registered_is_not_fatal(self):
        folder = self.put(self.toolkits, "v12.8", "bin")
        with mock.patch.object(os, "add_dll_directory", side_effect=PermissionError):
            self.assertUses(folder)

    # --- cuDNN

    def test_an_engine_that_uses_cudnn_gets_all_of_it(self):
        self.put(self.toolkits, "v12.8", "bin")
        for layout in (("bin",), ("bin", "12.9"), ("bin", "12.9", "x64")):
            with self.subTest(layout):
                cuda._loaded.clear()
                self.opened.clear()
                # The CUDA 13 build has the same names and must not be taken.
                self.put("NVIDIA", "CUDNN", "v9.9", "bin", "13.0", files=CUDNN_SET)
                folder = self.put("NVIDIA", "CUDNN", "v9." + str(len(layout)), *layout,
                                  files=CUDNN_SET)
                self.assertEqual(cuda.problem(OLD), "")
                self.assertEqual({os.path.join(folder, f) for f in CUDNN_SET},
                                 {p for p in self.opened if "cudnn" in os.path.basename(p)})
                for name in CUDNN_SET:
                    os.remove(os.path.join(folder, name))

    def test_part_of_cudnn_is_refused_before_it_can_end_the_process(self):
        self.put(self.toolkits, "v12.8", "bin")
        self.put("NVIDIA", "CUDNN", "v9", "bin", files=("cudnn64_9.dll",))
        self.assertIn("cudnn_ops64_9.dll", cuda.problem(OLD))

    def test_only_an_engine_that_uses_cudnn_asks_for_it(self):
        self.put(self.toolkits, "v12.8", "bin")
        self.assertEqual(cuda.problem("4.6.3"), "")
        self.assertIn("cudnn64_9.dll", cuda.problem(OLD))

    # --- what is said when it doesn't work

    def test_nothing_installed(self):
        said = cuda.problem(NEW)
        self.assertIn("were not found (cublas64_12.dll)", said)

    def test_another_version_installed(self):
        with mock.patch.dict(os.environ, {"CUDA_PATH": os.path.dirname(
                self.put(self.toolkits, "v13.0", "bin", files=("cublas64_13.dll",)))}):
            said = cuda.problem(NEW)
        self.assertIn("needs CUDA 12", said)
        self.assertIn("cublas64_13.dll", said)

    def test_found_but_refused_says_why_and_not_that_it_is_missing(self):
        folder = self.put(self.toolkits, "v12.8", "bin", files=("cublas64_12.dll",))
        for error, words in ((FileNotFoundError("x"), "cublasLt64_12.dll should be in"),
                             (windows_error(127), "another version"),
                             (windows_error(193), "damaged"),
                             (windows_error(5), "denied"),
                             (windows_error(1114), "the loader said no")):
            with self.subTest(words):
                self.refuse[folder] = error
                said = cuda.problem(NEW)
                self.assertIn(words, said)
                self.assertIn(folder, said)
                self.assertNotIn("not found", said)

    def test_the_reason_survives_pyinstallers_wrapper(self):
        folder = self.put(self.toolkits, "v12.8", "bin")
        wrapped = OSError("Failed to load dynlib/dll")
        wrapped.__cause__ = windows_error(193)
        self.refuse[folder] = wrapped
        self.assertIn("damaged", cuda.problem(NEW))

    def test_a_broken_copy_does_not_hide_a_good_one(self):
        bad = self.put(self.toolkits, "v12.9", "bin")
        self.refuse[bad] = windows_error(193)
        self.assertUses(self.put(self.toolkits, "v12.8", "bin"))


class WhisperDeviceTests(unittest.TestCase):
    def setUp(self):
        self.addCleanup(accel.reset_run)
        accel.reset_run()

    def device(self, gpus=1, problem="", forced="auto", mode="auto"):
        count = {"side_effect": gpus} if isinstance(gpus, Exception) else {"return_value": gpus}
        engine = types.SimpleNamespace(__version__=NEW,
                                       get_cuda_device_count=mock.Mock(**count))
        with mock.patch.dict(sys.modules, {"ctranslate2": engine}), \
                mock.patch.object(sys, "platform", "win32"), \
                mock.patch.object(accel, "mode", return_value=mode), \
                mock.patch("shorts_generator.config.LOCAL_WHISPER_DEVICE", forced), \
                mock.patch.object(cuda, "WINDOWS", True), \
                mock.patch.object(cuda, "problem", return_value=problem) as self.asked:
            return accel.whisper_device()

    def test_cuda_that_loads_is_used(self):
        self.assertEqual(self.device()[0], "cuda")

    def test_each_reason_for_the_cpu_is_its_own(self):
        self.assertEqual(self.device(gpus=0), ("cpu", "there is no NVIDIA GPU"))
        device, why = self.device(problem="cublas64_12.dll is damaged")
        self.assertEqual(device, "cpu")
        self.assertIn("cublas64_12.dll is damaged", why)
        device, why = self.device(gpus=RuntimeError("driver too old"))
        self.assertEqual(device, "cpu")
        self.assertIn("driver too old", why)

    def test_a_gpu_that_failed_is_not_called_missing_libraries(self):
        accel.mark_cuda_failed(RuntimeError("CUDA out of memory\nmore"))
        device, why = self.device()
        self.assertEqual(device, "cpu")
        self.assertIn("libraries loaded", why)
        self.assertIn("(CUDA out of memory)", why)
        accel.reset_run()
        self.assertEqual(self.device()[0], "cuda")

    def test_pinned_to_cuda_still_loads_the_libraries(self):
        self.assertEqual(self.device(forced="cuda")[0], "cuda")
        self.asked.assert_called_once_with(NEW)

    def test_cpu_only_never_touches_cuda(self):
        self.assertEqual(self.device(mode="cpu")[0], "cpu")
        self.asked.assert_not_called()

    def test_video_encoding_does_not_depend_on_cuda(self):
        accel.mark_cuda_failed("no")
        nvenc = ("h264_nvenc", "NVIDIA GPU (NVENC)")
        with mock.patch.object(accel, "probe_video", return_value=nvenc), \
                mock.patch.object(accel, "mode", return_value="auto"), \
                mock.patch.object(cuda, "problem", side_effect=AssertionError("asked")):
            self.assertEqual(accel.video_encoder(), nvenc)


class FallbackTests(unittest.TestCase):
    def test_a_gpu_that_dies_partway_finishes_on_the_cpu(self):
        from shorts_generator.local import transcriber
        used = []

        class Model:
            def __init__(self, _name, device, **_):
                self.device = device
                used.append(device)

            def transcribe(self, **_):
                def segments():
                    if self.device == "cuda":
                        raise RuntimeError("CUDA failed with error out of memory")
                    yield types.SimpleNamespace(start=0.0, end=1.0, text=" hello", words=None)
                return segments(), types.SimpleNamespace(
                    duration=1.0, language="en", language_probability=1.0)

        self.addCleanup(accel.reset_run)
        with tempfile.TemporaryDirectory() as d, \
                mock.patch.object(transcriber, "_find_cached_transcript", return_value=None), \
                mock.patch.object(transcriber, "whisper_model_class", return_value=Model), \
                mock.patch.object(transcriber, "_register_cuda_dlls"), \
                mock.patch.object(transcriber, "_source_seconds", return_value=1.0), \
                mock.patch.object(transcriber, "read_audio", return_value=[]), \
                mock.patch.object(transcriber, "_write_srt_cache", return_value=d), \
                mock.patch.object(accel, "whisper_device", return_value=("cuda", "")):
            got = transcriber.transcribe_local(os.path.join(d, "clip.mp4"))
        self.assertEqual(used, ["cuda", "cpu"])
        self.assertEqual([s["text"] for s in got["segments"]], ["hello"])
        self.assertIn("out of memory", accel._cuda_error)


if __name__ == "__main__":
    unittest.main()
