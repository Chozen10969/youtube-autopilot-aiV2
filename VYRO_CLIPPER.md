# Vyro Clipper (separate Streamlit page)

The app now includes a separate **Vyro Clipper** page under Streamlit's sidebar navigation. The existing Musik Anak app and its scheduled GitHub Actions workflow are unchanged.

## Current v1 capabilities
- Upload a locally owned or campaign-authorized source video.
- Enter campaign name, brief, source URL, post hook, and caption/disclosure notes.
- Select a start offset, clip duration, and output aspect ratio.
- Render an MP4 with FFmpeg using a center crop:
  - 9:16 vertical (1080×1920)
  - 1:1 square (1080×1080)
  - 16:9 landscape (1920×1080)
- Download the clip and a text file containing posting notes.

## Important boundaries
- This is assisted clipping, not automatic AI highlight detection.
- It does not download video from third-party URLs.
- It does not publish to social accounts or submit posts to Vyro.
- There is no public Vyro creator submission API documented for this workflow; creators must use the Vyro UI after joining a campaign.
- The creator must have permission to use the source footage and follow the exact campaign brief, platform rules, and disclosure requirements.
- No artificial views, engagement, or account automation.

## Use
Open the Streamlit app and select **Vyro Clipper** in the sidebar. Upload an authorized MP4/MOV/WebM source, set the clip interval and aspect ratio, then render and review the result before posting.

Vyro Creator: https://vyro.com/creators
