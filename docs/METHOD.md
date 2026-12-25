# How TrueRig works, and how well

## The question

A robot training recording holds two stories: the video, and the log of joint angles with a camera pose. A model learns the link between them, so an error in the link is learned too. TrueRig asks the video itself where the camera was and when each picture was taken, then compares that with the log.

## The measurement

1. Corners are followed through the video, forwards and backwards. Tracks that do not come back to where they started are dropped.
2. The joint angles give the motion of every arm link. Each track belongs to one link, the hand or the background, and has one unknown fixed point on it.
3. One model explains every track:

   `pixel = lens(camera * link motion(t + clock + row * readout) * point)`

   Unknown: the camera pose, focal length, centre, lens bend, clock offset, sensor readout time, and every point. The points are removed algebraically, which keeps the solve small. Large misfits are down-weighted.
4. No starting guess from the log is needed. Fixed cameras start from a robust pose search. Cameras on the arm start from matching their rotation to the hand's rotation.
5. The range on each answer comes from how much the answer moves between tracks and between moments, widened by a factor fixed before the final labs were opened, with a floor learned from repeated recordings.
6. Points that were kept out of the solve are used to compare the logged and the corrected camera.

The answer is pass, fail or can't tell. It is only pass or fail when the whole 95% range is on one side of the limit. It refuses when the arm hardly moves, too few points are seen, or the solve disagrees with itself.

## Results on real recordings

All from DROID, the public Franka dataset, using raw recordings. Rules were frozen before the six labs below were opened.

| Test | Result |
| --- | --- |
| Fixed cameras: left and right eye solved apart, compared with the factory geometry between them, 84 of 96 answered | median 6.4 mm and 0.63 deg, 90% within 14.6 mm, worst 33 mm |
| Wrist cameras, same test, 26 of 38 answered | median 4.0 mm and 0.45 deg, 90% within 10.1 mm |
| The logged calibrations on the same test | fixed 5.9 mm and 0.88 deg, wrist 8.4 mm and 1.09 deg |
| Refused | 10% of fixed views, 24% of wrist views |
| Clock, 231 views, against the 41 ms that the recording code subtracts | median 42.6 ms, 98.3% within 5 ms, all within 10 ms |
| Simple clock check (image motion against joint speed), same views | 7 to 8% within 10 ms |
| Same camera, different recordings (48 recordings, 6 sessions) | 6.5 mm fixed, 6.1 mm wrist; inside the stated range 95.5% and 97.2% of the time |
| Made-up recordings with exact truth | under 2 mm, about 0.1 ms |

In 94 recordings picked at random from 12 labs, with 231 of 279 cameras answered:

- 31% of fixed cameras had a logged pose that puts the hand more than 5 cm from where the video shows it. The median was 25 mm.
- 13 of 65 answered wrist views were upside down against their calibration, in 9 labs. The sensor readout direction, which the calibration does not touch, agrees: it runs backwards in 86% of flipped views and in none of the normal ones.
- On points kept out of the solve, the corrected camera missed by 1.07 px (fixed) and 0.80 px (wrist), against 2.51 px and 6.05 px for the logged one.

## Limits

- One recording gives placement to about 18 mm either way. Several recordings of one rig bring it down. It cannot certify a 2 to 5 mm tip error.
- The two-eye test cannot see an error that both eyes share.
- Real data so far is Franka arms in DROID only. Other arms need their joint table and a test of their own.
- The LeRobot reader has been tested only on made-up recordings saved in that format.
- It compares video with the log. If the joint readings themselves are wrong, it sees a misfit but does not say which joint.
- Video of people without a robot log is not supported.

## Earlier work this stands on

Hand-eye calibration, self-calibration from motion, rolling shutter models and camera-to-motion clock estimation are all established fields. Recent papers also correct DROID camera poses (CalibAll, arXiv 2511.17001; MEMS-HEC, arXiv 2612.06050). What we did not find in one tool is camera pose, lens, clock and readout solved together from plain corners, with a tested range on each answer and a refusal when the video cannot settle it.

## Run it again

See `validation/README.md`.
