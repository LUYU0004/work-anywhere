"""Regenerate the dependency-free Work Anywhere Xcode project and icon."""

from pathlib import Path
import hashlib
import json

from PIL import Image, ImageDraw, ImageFont

ROOT = Path(__file__).resolve().parent
APP = ROOT / "Working996"
PROJECT = ROOT / "Working996.xcodeproj"
PROJECT.mkdir(exist_ok=True)


def uid(name: str) -> str:
    return hashlib.sha1(name.encode()).hexdigest()[:24].upper()


objects = {}


def add(object_name, isa, **fields):
    key = uid(object_name)
    objects[key] = {"isa": isa, **fields}
    return key


sources = sorted(path.name for path in APP.glob("*.swift"))
source_refs = [add(f"ref:{name}", "PBXFileReference", lastKnownFileType="sourcecode.swift",
                   path=name, sourceTree="<group>") for name in sources]
source_builds = [add(f"build:{name}", "PBXBuildFile", fileRef=ref)
                 for name, ref in zip(sources, source_refs)]
assets = add("assets", "PBXFileReference", lastKnownFileType="folder.assetcatalog",
             path="Assets.xcassets", sourceTree="<group>")
assets_build = add("build:assets", "PBXBuildFile", fileRef=assets)
product = add("product", "PBXFileReference", explicitFileType="wrapper.application",
              includeInIndex="0", path="Working996.app", sourceTree="BUILT_PRODUCTS_DIR")
app_group = add("app_group", "PBXGroup", children=source_refs + [assets],
                path="Working996", sourceTree="<group>")
products = add("products", "PBXGroup", children=[product], name="Products", sourceTree="<group>")
main = add("main", "PBXGroup", children=[app_group, products], sourceTree="<group>")
sources_phase = add("sources", "PBXSourcesBuildPhase", buildActionMask="2147483647",
                    files=source_builds, runOnlyForDeploymentPostprocessing="0")
resources_phase = add("resources", "PBXResourcesBuildPhase", buildActionMask="2147483647",
                      files=[assets_build], runOnlyForDeploymentPostprocessing="0")
frameworks_phase = add("frameworks", "PBXFrameworksBuildPhase", buildActionMask="2147483647",
                       files=[], runOnlyForDeploymentPostprocessing="0")

project_configs, target_configs = [], []
for name in ("Debug", "Release"):
    project_settings = {
        "ALWAYS_SEARCH_USER_PATHS": "NO", "CLANG_ENABLE_MODULES": "YES",
        "CLANG_ENABLE_OBJC_ARC": "YES", "SDKROOT": "iphoneos",
        "IPHONEOS_DEPLOYMENT_TARGET": "16.0", "SWIFT_VERSION": "5.0",
        "DEBUG_INFORMATION_FORMAT": "dwarf" if name == "Debug" else "dwarf-with-dsym",
        "SWIFT_OPTIMIZATION_LEVEL": "-Onone" if name == "Debug" else "-O",
        "ENABLE_TESTABILITY": "YES" if name == "Debug" else "NO",
        "SWIFT_ACTIVE_COMPILATION_CONDITIONS": "DEBUG $(inherited)" if name == "Debug" else "$(inherited)",
    }
    project_configs.append(add("project:" + name, "XCBuildConfiguration",
                               buildSettings=project_settings, name=name))
    target_settings = {
        "ASSETCATALOG_COMPILER_APPICON_NAME": "AppIcon",
        "CODE_SIGN_STYLE": "Automatic", "CURRENT_PROJECT_VERSION": "1",
        "MARKETING_VERSION": "0.1.0", "GENERATE_INFOPLIST_FILE": "YES",
        "INFOPLIST_KEY_CFBundleDisplayName": "Work Anywhere",
        "INFOPLIST_KEY_UIApplicationSceneManifest_Generation": "YES",
        "INFOPLIST_KEY_UILaunchScreen_Generation": "YES",
        "INFOPLIST_KEY_UIUserInterfaceStyle": "Light",
        "INFOPLIST_KEY_UISupportedInterfaceOrientations": "UIInterfaceOrientationPortrait",
        "PRODUCT_BUNDLE_IDENTIFIER": "com.oridock.working996",
        "PRODUCT_NAME": "$(TARGET_NAME)", "TARGETED_DEVICE_FAMILY": "1",
        "SUPPORTED_PLATFORMS": "iphoneos iphonesimulator",
        "SUPPORTS_MACCATALYST": "NO", "SUPPORTS_MAC_DESIGNED_FOR_IPHONE_IPAD": "NO",
        "LD_RUNPATH_SEARCH_PATHS": ["$(inherited)", "@executable_path/Frameworks"],
    }
    target_configs.append(add("target:" + name, "XCBuildConfiguration",
                              buildSettings=target_settings, name=name))

project_list = add("project_configs", "XCConfigurationList", buildConfigurations=project_configs,
                   defaultConfigurationIsVisible="0", defaultConfigurationName="Release")
target_list = add("target_configs", "XCConfigurationList", buildConfigurations=target_configs,
                  defaultConfigurationIsVisible="0", defaultConfigurationName="Release")
target = add("target", "PBXNativeTarget", buildConfigurationList=target_list,
             buildPhases=[sources_phase, frameworks_phase, resources_phase], buildRules=[],
             dependencies=[], name="Working996", productName="Working996",
             productReference=product, productType="com.apple.product-type.application")
root = add("project", "PBXProject", attributes={"BuildIndependentTargetsInParallel": "YES",
            "LastUpgradeCheck": "1500", "TargetAttributes": {target: {"CreatedOnToolsVersion": "15.0"}}},
           buildConfigurationList=project_list, compatibilityVersion="Xcode 14.0",
           developmentRegion="zh-Hans", hasScannedForEncodings="0",
           knownRegions=["zh-Hans", "en", "Base"], mainGroup=main,
           productRefGroup=products, projectDirPath="", projectRoot="", targets=[target])


def serialize(value, depth=0):
    prefix = "\t" * depth
    if isinstance(value, dict):
        return "{\n" + "".join("\t" * (depth + 1) + json.dumps(key, ensure_ascii=False)
                              + " = " + serialize(item, depth + 1) + ";\n"
                              for key, item in value.items()) + prefix + "}"
    if isinstance(value, list):
        return "(\n" + "".join("\t" * (depth + 1) + serialize(item, depth + 1)
                              + ",\n" for item in value) + prefix + ")"
    return json.dumps(value, ensure_ascii=False)


tree = {"archiveVersion": "1", "classes": {}, "objectVersion": "56",
        "objects": objects, "rootObject": root}
(PROJECT / "project.pbxproj").write_text("// !$*UTF8*$!\n" + serialize(tree) + "\n",
                                      encoding="utf-8")
scheme_dir = PROJECT / "xcshareddata" / "xcschemes"
scheme_dir.mkdir(parents=True, exist_ok=True)
ref = (f'<BuildableReference BuildableIdentifier="primary" BlueprintIdentifier="{target}" '
       'BuildableName="Working996.app" BlueprintName="Working996" '
       'ReferencedContainer="container:Working996.xcodeproj"/>')
(scheme_dir / "Working996.xcscheme").write_text(f'''<?xml version="1.0" encoding="UTF-8"?>
<Scheme LastUpgradeVersion="1500" version="1.3">
  <BuildAction parallelizeBuildables="YES" buildImplicitDependencies="YES"><BuildActionEntries><BuildActionEntry buildForTesting="YES" buildForRunning="YES" buildForProfiling="YES" buildForArchiving="YES" buildForAnalyzing="YES">{ref}</BuildActionEntry></BuildActionEntries></BuildAction>
  <TestAction buildConfiguration="Debug" selectedDebuggerIdentifier="Xcode.DebuggerFoundation.Debugger.LLDB" selectedLauncherIdentifier="Xcode.IDEFoundation.Launcher.LLDB" shouldUseLaunchSchemeArgsEnv="YES"><Testables/></TestAction>
  <LaunchAction buildConfiguration="Debug" selectedDebuggerIdentifier="Xcode.DebuggerFoundation.Debugger.LLDB" selectedLauncherIdentifier="Xcode.IDEFoundation.Launcher.LLDB" launchStyle="0" useCustomWorkingDirectory="NO" ignoresPersistentStateOnLaunch="NO" debugDocumentVersioning="YES"><BuildableProductRunnable runnableDebuggingMode="0">{ref}</BuildableProductRunnable></LaunchAction>
  <ProfileAction buildConfiguration="Release" shouldUseLaunchSchemeArgsEnv="YES" savedToolIdentifier="" useCustomWorkingDirectory="NO" debugDocumentVersioning="YES"><BuildableProductRunnable runnableDebuggingMode="0">{ref}</BuildableProductRunnable></ProfileAction>
  <AnalyzeAction buildConfiguration="Debug"/>
  <ArchiveAction buildConfiguration="Release" revealArchiveInOrganizer="YES"/>
</Scheme>''', encoding="utf-8")

catalog = APP / "Assets.xcassets"
icon_dir = catalog / "AppIcon.appiconset"
icon_dir.mkdir(parents=True, exist_ok=True)
(catalog / "Contents.json").write_text('{"info":{"author":"xcode","version":1}}\n', encoding="utf-8")
(icon_dir / "Contents.json").write_text(json.dumps({
    "images": [{"filename": "AppIcon.png", "idiom": "universal", "platform": "ios",
                "size": "1024x1024"}], "info": {"author": "xcode", "version": 1}
}, indent=2) + "\n", encoding="utf-8")
image = Image.new("RGB", (1024, 1024), (247, 248, 245))
draw = ImageDraw.Draw(image)
draw.rounded_rectangle((92, 92, 932, 932), radius=210, fill=(46, 60, 52))
font_paths = (Path("C:/Windows/Fonts/segoeuib.ttf"),
              Path("/System/Library/Fonts/Supplemental/Arial Bold.ttf"))
font_path = next((path for path in font_paths if path.exists()), None)
font = ImageFont.truetype(str(font_path), 300) if font_path else ImageFont.load_default()
draw.text((512, 505), "WA", font=font, anchor="mm", fill=(255, 255, 255))
image.save(icon_dir / "AppIcon.png")
print(f"Generated Working996.xcodeproj with {len(sources)} Swift files")
