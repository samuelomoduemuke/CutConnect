
// How the Google sign-in process works:
/**
 * Someone presses Sign In with Google.
 * A Google window opens, and they pick an account.
 * Google provides a token.
 * The page sends the token to the Flask server.
 * If sign in succeeds, the user is redirected to the home page.
 * If sign in fails, an error message is displayed.
 */



import { initializeApp } from "https://www.gstatic.com/firebasejs/13.4.0/firebase-app.js"; // switches firebase on
import { getAuth, GoogleAuthProvider, signInWithPopup } // getAuth gets the manager that checks who's allowed in
                                                        // GoogleAuthProvider allows users in using their Google account
                                                        // signInWithPopup opens a popup window for the user to sign in with their Google account
from "https://www.gstatic.com/firebasejs/13.4.0/firebase-auth.js";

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
const app = initializeApp(firebaseConfig); // app switches firebase on and allows the app to use firebase services
const auth = getAuth(app); // uses app to retrieve the authentication service for the app
auth.languageCode = "en"; // the google login window will be in English
const provider = new GoogleAuthProvider(); // the provider for authentication is Google, so users can sign in with their Google account

// sign in logic - when someone presses the sign in button
const googleLogin = async () => { // these are the instructions for googlelogin, which is called when the user presses the sign in button
  try { // attempt to sign in with google, if it fails, catch the error and display it to the user
    const result = await signInWithPopup(auth, provider); // pop up window opens for user to select their google account
                                                          // the method takes in the authentication service and the provider
                                                          // await means to wait for the user to select their account
    const user = result.user; // google returns the user's name and email and stores in the user variable
    console.log("Signed in as:", user.email); // this shows the user has signed in
                                              // it displays the user's email in the console (only developer can see)

    // Token the Flask backend will verify
    const idToken = await user.getIdToken(); // the token is gotten from google user object
                                             // confirms that the user is who they are and grants access to the app
    console.log("ID token ready to send to Flask"); // this shows the token is ready to be sent to the backend for verification

    await fetch("/api/v1/auth/google", { // waits to send token to FLask backend for verification
                                         // Flask will then find the user's record or create a new one if it doesn't exist
      method: "POST",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify({ id_token: idToken })
    });

  } catch (error) { // displays the error in the console and on the page if the user fails to sign in
    console.error(error.code, error.message);
    document.getElementById("error-msg").textContent =
      "Sign in failed. Please try again.";
  }
};

// below finds the google login button and runs the googleLogin function when the button is clicked
document.getElementById("google-login").addEventListener("click", googleLogin);