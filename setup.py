from setuptools import setup, find_packages

setup(
    name="obb",
    version="1.0.1",
    description="obb - High-Performance Python Bot Automation & Computer Vision Library",
    long_description=open("README.md", encoding="utf-8").read(),
    long_description_content_type="text/markdown",
    packages=find_packages(),
    install_requires=[
        "mss>=10.0.0",
        "opencv-python>=4.8.0",
        "numpy>=1.24.0",
        "pynput>=1.8.0",
        "pygetwindow>=0.0.9",
        "pillow>=10.0.0",
    ],
    python_requires=">=3.9",
    classifiers=[
        "Programming Language :: Python :: 3",
        "Operating System :: Microsoft :: Windows",
        "Topic :: Software Development :: Libraries :: Python Modules",
    ],
)
