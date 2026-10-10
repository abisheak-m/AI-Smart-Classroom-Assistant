import cv2
import time


def check_liveness():

    cap = cv2.VideoCapture(0)

    start_time = time.time()
    moved = False

    previous_frame = None

    while True:

        ret, frame = cap.read()

        if not ret:
            break

        cv2.putText(
            frame,
            "VERIFYING... MOVE YOUR HEAD",
            (30, 40),
            cv2.FONT_HERSHEY_SIMPLEX,
            0.8,
            (0, 255, 0),
            2
        )

        gray = cv2.cvtColor(
            frame,
            cv2.COLOR_BGR2GRAY
        )

        if previous_frame is not None:

            difference = cv2.absdiff(
                gray,
                previous_frame
            )

            change = difference.mean()

            if change > 3:
                moved = True

        previous_frame = gray

        cv2.namedWindow("Live Verification", cv2.WINDOW_NORMAL)
        cv2.imshow("Live Verification", frame)
        cv2.setWindowProperty(
    "Live Verification",
    cv2.WND_PROP_TOPMOST,
    1
)


        if time.time() - start_time > 5 and moved:
         break


        if cv2.waitKey(1) & 0xFF == ord('q'):
            break


    cap.release()
    cv2.destroyAllWindows()

    # Give Windows time to release the webcam
    time.sleep(2)

    return moved