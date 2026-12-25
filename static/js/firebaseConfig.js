// How the Google sign-in process works:
/**
 * Someone presses Sign In with Google.
 * A Google window opens, and they pick an account.
 * Google provides a token.
 * The page sends the token to the Flask server (with a CSRF token for security).
 * Flask checks the token and creates a session cookie.
 * If sign in succeeds, the user is redirected to the home page (or the hair profile page if they're new).
 * If sign in fails, an error message is displayed.
 */


// switches firebase on
import { initializeApp } from "https://www.gstatic.com/firebasejs/13.4.0/firebase-app.js";

// getAuth gets the manager that checks who's allowed in
// GoogleAuthProvider allows users in using their Google account
// signInWithPopup opens a popup window for the user to sign in with their Google account
// signOut clears Firebase's temporary login in the browser once Flask has created its own session
// setPersistence + inMemoryPersistence stop Firebase saving the login in the browser (Flask's cookie is the only record)
import {
  getAuth,
  GoogleAuthProvider,
  signInWithPopup,
  signOut,
  setPersistence,
  inMemoryPersistence
} from "https://www.gstatic.com/firebasejs/13.4.0/firebase-auth.js";


// Your web app's Firebase configuration
const firebaseConfig = {
  apiKey: "AIzaSyCD8FbgL3b_0uruPSJx4G29PoeF_rQ7E2E",
  authDomain: "cutconnect-oauth.firebaseapp.com",
  projectId: "cutconnect-oauth",
  storageBucket: "cutconnect-oauth.firebasestorage.app",
  messagingSenderId: "156653998165",
  appId: "1:156653998165:web:cbfe7bd5feea6093d944dc"
};


// Initialize Firebase app
const app = initializeApp(firebaseConfig);  // app switches firebase on and allows the app to use firebase services
const auth = getAuth(app);                  // uses app to retrieve the authentication service for the app
auth.languageCode = "en";                   // the google login window will be in English
const provider = new GoogleAuthProvider();  // the provider for authentication is Google, so users can sign in with their Google account


// the button starts disabled until the CSRF token has arrived from Flask
const loginButton = document.getElementById("googleSignInBtn");
loginButton.disabled = true;


// CSRF token - a random value from Flask that proves the login request came from the page
let csrfToken = "";

const prepareCsrf = async () => {
  const res = await fetch("/api/csrf", { credentials: "same-origin" });  // asks Flask for a CSRF token
  if (!res.ok) throw new Error("Could not initialise session security");
  csrfToken = (await res.json()).csrfToken;  // stores the token so it can be sent with the login request
};


// sign in logic - when someone presses the sign in button
// these are the instructions for googleLogin, which is called when the user presses the sign in button
const googleLogin = async () => {
  loginButton.disabled = true;                                // stops double clicks while signing in
  document.getElementById("error-msg").textContent = "";      // clears any old error message

  try {
    // attempt to sign in with google, if it fails, catch the error and display it to the user

    // Firebase keeps the login in memory only, not in browser storage
    await setPersistence(auth, inMemoryPersistence);

    // pop up window opens for user to select their google account
    // the method takes in the authentication service and the provider
    // await means to wait for the user to select their account
    const result = await signInWithPopup(auth, provider);

    // google returns the user's name and email and stores in the user variable
    const user = result.user;

    // this shows the user has signed in
    // it displays the user's email in the console (only developer can see)
    console.log("Signed in as:", user.email);

    let nextPage = "/";  // where to send the user afterwards ("/" or "/hairprofile")

    try {
      // try/finally so the Firebase sign out always runs, even if Flask rejects the token

      // Token the Flask backend will verify
      // the token is gotten from google user object
      // confirms that the user is who they are and grants access to the app
      const idToken = await user.getIdToken();

      // this shows the token is ready to be sent to the backend for verification
      console.log("ID token ready to send to Flask");

      // waits to send token to Flask backend for verification
      // Flask will then find the user's record or create a new one if it doesn't exist
      const res = await fetch("/api/session/login", {
        method: "POST",
        credentials: "same-origin",  // lets the browser accept the session cookie Flask sends back
        headers: {
          "Content-Type": "application/json",
          "X-CSRF-Token": csrfToken  // sends the CSRF token so Flask can check it
        },
        body: JSON.stringify({ idToken: idToken })  // key must match the Flask route (idToken)
      });

      const data = await res.json();  // reads Flask's reply

      // if Flask says no, treat it as a failed sign in
      if (!res.ok) {
        const err = new Error(data.error || "Session login failed");
        err.fromServer = true;
        throw err;
      }

      nextPage = data.nextPage;  // Flask tells us where to go next
    } finally {
      // clears Firebase's temporary login, Flask's session cookie is now the only login record
      await signOut(auth);
    }

    // redirects the user to the home page, or the hair profile page for new users
    window.location.href = nextPage;

  } catch (error) {
    console.error(error.code, error.message);

    // Firebase error codes -> friendly text ("" means stay silent)
    const messages = {
      "auth/popup-closed-by-user": "",
      "auth/cancelled-popup-request": "",
      "auth/popup-blocked": "Your browser blocked the sign-in pop-up. Please allow pop-ups and try again.",
      "auth/unauthorized-domain": "This web address isn't authorised for sign in. Use http://localhost:5000.",
      "auth/network-request-failed": "Network problem. Check your connection and try again."
    };

    const errorBox = document.getElementById("error-msg");
    if (error.code in messages) {
      errorBox.textContent = messages[error.code];
    } else if (error.fromServer) {
      errorBox.textContent = error.message;   // e.g. "Database error"
    } else {
      errorBox.textContent = "Sign in failed. Please try again.";
    }
    loginButton.disabled = false;
  }
};


// below finds the google login button and runs the googleLogin function when the button is clicked
loginButton.addEventListener("click", googleLogin);


// get the CSRF token as soon as the page loads, then enable the button
prepareCsrf()
  .then(() => {
    loginButton.disabled = false;
  })
  .catch((error) => {
    console.error(error.message);
    document.getElementById("error-msg").textContent =
      "Could not start sign in. Please refresh the page.";
  });