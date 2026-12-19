import { bases } from './fantasyProportions';

//#GPT: both 300 cm forms share a build. The plated scan has a 3.595 m span.
const giantForm={...bases.goblin,height:300,shoulders:16,chest:14,pelvis:14,head:15,neckWidth:18,neckLength:-8,
  arms:-9,legs:-10,hands:9,feet:13,giant:100,lean:0,full:0,muscle:100};
// Both the live constructor and Godot use the same fitted T-pose presets.
// The reference name supplies height. Normalized fingertip spans are 1.403 and 1.492.
export const reachPresets={
  longLean:{...bases.goblin,height:175,shoulders:4,hands:22,chest:-5,head:-8,
    longArms:83,lean:76,full:0,muscle:0},
  longStrong:{...bases.goblin,height:200,shoulders:16,hands:22,chest:8,head:-10,
    longArms:100,lean:0,full:0,muscle:88},
  giantForm,
  chitinForm:{...giantForm,arms:15,chitin:100},
};
export type ReachKey=keyof typeof reachPresets;
