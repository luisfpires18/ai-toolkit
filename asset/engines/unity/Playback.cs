// Playback facts for the engine smoke test, called from ToolkitSmoke.Run: reimports Assets/Fixture/humanoid.fbx as a
// Humanoid, its avatar built from the file's own skeleton and the rig contract's bone map (humanoid_avatar.txt, one
// "BlenderBone=HumanBodyBones" per line), then reports whether Unity made a valid human avatar and each clip's length.
// Facts only; asset/engines/compare.py decides pass or fail.
using System;
using System.Collections.Generic;
using System.IO;
using System.Linq;
using UnityEditor;
using UnityEngine;

public static class ToolkitPlayback
{
    public static Dictionary<string, object> Humanoid(string folder)
    {
        var result = new Dictionary<string, object>();
        var path = $"{folder}/humanoid.fbx";
        var map = Path.Combine(folder, "humanoid_avatar.txt");
        if (!File.Exists(path) || !File.Exists(map))
        {
            result["error"] = "humanoid.fbx or humanoid_avatar.txt missing";
            return result;
        }
        var root = AssetDatabase.LoadAssetAtPath<GameObject>(path);
        var skeleton = root.GetComponentsInChildren<Transform>(true).Select(t => new SkeletonBone
        {
            name = t.name, position = t.localPosition, rotation = t.localRotation, scale = t.localScale,
        }).ToArray();
        var human = File.ReadAllLines(map).Where(line => line.Contains("=")).Select(line =>
        {
            var pair = line.Split('=');
            var bone = new HumanBone
            {
                boneName = pair[0].Trim(),
                humanName = HumanTrait.BoneName[(int)Enum.Parse(typeof(HumanBodyBones), pair[1].Trim())],
            };
            bone.limit.useDefaultValues = true;
            return bone;
        }).ToArray();
        var importer = (ModelImporter)AssetImporter.GetAtPath(path);
        var description = importer.humanDescription;
        description.human = human;
        description.skeleton = skeleton;
        importer.animationType = ModelImporterAnimationType.Human;
        importer.avatarSetup = ModelImporterAvatarSetup.CreateFromThisModel;
        importer.humanDescription = description;
        importer.SaveAndReimport();

        var assets = AssetDatabase.LoadAllAssetsAtPath(path);
        var avatar = assets.OfType<Avatar>().FirstOrDefault();
        result["avatar"] = new Dictionary<string, object>
        {
            ["found"] = avatar != null,
            ["valid"] = avatar != null && avatar.isValid,
            ["human"] = avatar != null && avatar.isHuman,
            ["mapped"] = avatar != null ? avatar.humanDescription.human.Length : 0,
            ["animation_type"] = ((ModelImporter)AssetImporter.GetAtPath(path)).animationType.ToString(),
        };
        var clips = new Dictionary<string, object>();
        foreach (var clip in assets.OfType<AnimationClip>().Where(c => !c.name.StartsWith("__preview__")))
            clips[clip.name] = new Dictionary<string, object>
            {
                ["length"] = clip.length, ["frame_rate"] = clip.frameRate, ["human_motion"] = clip.humanMotion,
            };
        result["clips"] = clips;
        return result;
    }
}
