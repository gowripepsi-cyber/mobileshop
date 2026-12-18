import subprocess
import sys
import os

def build():
    print("=" * 60)
    print("Building Mobile Shop Management System Executable (.exe)")
    print("=" * 60)

    spec_file = "Mobile_Shop_Management_System.spec"
    if not os.path.exists(spec_file):
        print(f"Error: {spec_file} not found!")
        sys.exit(1)

    cmd = [
        sys.executable,
        "-m", "PyInstaller",
        "--clean",
        "-y",
        spec_file
    ]

    print("Running command:", " ".join(cmd))
    res = subprocess.run(cmd)

    if res.returncode == 0:
        bundle_dir = os.path.abspath(os.path.join("dist", "Mobile Shop Management System"))
        exe_path = os.path.join(bundle_dir, "Mobile Shop Management System.exe")
        print("\n" + "=" * 60)
        print("BUILD SUCCESSFUL!")
        print(f"Bundle folder: {bundle_dir}")
        print(f"Executable output: {exe_path}")
        if os.path.exists(bundle_dir):
            total_bytes = sum(
                os.path.getsize(os.path.join(r, fn))
                for r, _, fns in os.walk(bundle_dir)
                for fn in fns
            )
            print(f"Bundle Folder Size: {total_bytes / (1024 * 1024):.2f} MB")
        print("=" * 60)
    else:
        print("\nBUILD FAILED with exit code:", res.returncode)
        sys.exit(res.returncode)

if __name__ == "__main__":
    build()
